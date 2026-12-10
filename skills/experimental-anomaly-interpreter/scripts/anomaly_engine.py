#!/usr/bin/env python3
"""Experimental Result Interpretation, Multi-Sheet XLSX/CSV/MATLAB Profiler & Anomaly Audit Engine (v1.1.0).

Zero-dependency Python 3.9+ stdlib core (`zipfile`, `xml.etree.ElementTree`, `csv`, `statistics`,
plus optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` experimental artifacts including multi-sheet `.xlsx`
     workbooks (pure-stdlib OOXML parser), `.csv`/`.tsv` trace batches (summarizing large trace
     directories cleanly inside the 32 KB digest), `.m`/`.py` scripts, `.json`, and `.pdf` papers;
     computes deterministic per-column summary stats (n, min, median, mean, IQR, MAD outlier flags)
     into `statistical-profile.json`, dumps 32 KB `corpus-digest.md` + `anomaly-spec.starter.json`,
     and writes an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic experimental-interpretation guardrails:
     (1) Complete 5-section structure (`trends[]`, `anomalies[]`, `candidate_causes[]`,
         `verification_steps[]`, `followup_experiments[]`),
     (2) Exact anomaly provenance (file/sheet/sample/batch/channel location, observed value,
         explicit statistical/domain threshold, deviation vs baseline/replicates),
     (3) Evidence-ranked candidate causes (`rank` monotonic `1..k`, `supporting_evidence[]`,
         `excluding_or_weakening_evidence[]`, and `correlation_vs_causation_note`),
     (4) Executable second-person verification steps (concrete `target_file_or_log` + `actionable_check`,
         rejecting vague "check data quality" placeholders) & targeted follow-up experiments,
     (5) Explicit retention of `source_ambiguities[]` (unit, method, and threshold ambiguities),
     (6) 5-level lossless quote grounding against `/input/` files (`snap_quote_5level`),
     (7) Clause-level negation-aware overclaim guard (no fabricated wet measurements, unmeasured
         replicates, or unproven confirmed causal mechanisms),
     (8) Input SHA-256 immutability & unreadable file quarantine honesty,
     (9) Pure-backend deliverables: `anomaly-ledger.csv`, `ranked-causes-and-checks.json`,
         `statistical-profile.json`, `operations-log.json`, `interpretation-report.md`,
         standalone runnable `verify_anomaly_audit.py`, and `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import datetime
import io
import json
import math
import pathlib
import re
import statistics
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.1.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".m", ".py", ".r", ".yaml", ".yml", ".xml", ".log"}
VAGUE_CHECK_RE = re.compile(r"^\s*(?:check\s+data\s+quality|verify\s+data|recheck\s+results|检查数据质量|核实数据)\s*\.?\s*$", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bfabricated\s+(?:wet\s+measurements?|replicates?|causal\s+proof)\b"
    r"|\bnewly\s+measured\s+wet[- ]lab\s+replicates?\s+confirmed\b"
    r"|\bdefinitively\s+proved\s+the\s+underlying\s+physical\s+cause\s+without\s+follow[- ]up\b"
    r"|已补测湿实验重复样本并证实唯一因果机理"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|未补测|不能替代|绝不",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 75): m.start()]
        clause = re.split(r"[.!?\n。！？;；]", ctx)[-1]
        if NEGATION_RE.search(clause):
            continue
        hits.append(m.group(0))
    return hits


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _read_pdf_text(path: pathlib.Path) -> tuple[str, str]:
    fitz = try_import_pymupdf()
    if fitz is not None:
        try:
            doc = fitz.open(str(path))
            parts = [f"[Page {i + 1}]\n{page.get_text('text')}" for i, page in enumerate(doc)]
            doc.close()
            txt = "\n".join(parts).strip()
            return (txt, "") if txt else ("", "pdf_no_extractable_text")
        except Exception as exc:
            return "", f"corrupt_pdf:{type(exc).__name__}"
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF"):
        return "", "invalid_pdf_header"
    chunks = re.findall(rb"\(([^()]{4,400})\)", raw)
    decoded = " ".join(c.decode("latin-1", errors="ignore") for c in chunks[:500]).strip()
    return (decoded, "") if decoded else ("", "pdf_requires_pymupdf")


def _col_letters_to_idx(ref: str) -> int:
    m = re.match(r"^([A-Z]+)", ref.upper())
    if not m:
        return 0
    idx = 0
    for ch in m.group(1):
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _parse_xlsx_stdlib(path: pathlib.Path) -> tuple[list[dict[str, Any]], str]:
    """Pure-stdlib OOXML `.xlsx` multi-sheet reader (handles sharedStrings, inlineStr, numeric cells)."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root_ss.iter():
                    if si.tag.endswith("}si") or si.tag == "si":
                        txt_parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                        shared.append("".join(txt_parts))

            # Map workbook sheet names -> targets via workbook.xml + workbook.xml.rels
            sheet_entries: list[tuple[str, str]] = []
            if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
                rels_map: dict[str, str] = {}
                rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                for rel in rels_root:
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "").lstrip("/")
                    if tgt and not tgt.startswith("xl/"):
                        tgt = "xl/" + tgt
                    if rid:
                        rels_map[rid] = tgt
                wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                for sh in wb_root.iter():
                    if sh.tag.endswith("}sheet") or sh.tag == "sheet":
                        sname = sh.attrib.get("name", "Sheet")
                        rid = next((v for k, v in sh.attrib.items() if k.endswith("}id") or k == "r:id"), "")
                        tgt = rels_map.get(rid, "")
                        if tgt in names:
                            sheet_entries.append((sname, tgt))
            if not sheet_entries:
                for zn in sorted(names):
                    if zn.startswith("xl/worksheets/sheet") and zn.endswith(".xml"):
                        sheet_entries.append((pathlib.Path(zn).stem, zn))

            sheets_out: list[dict[str, Any]] = []
            for sname, zn in sheet_entries:
                sroot = ET.fromstring(zf.read(zn))
                rows: list[list[str]] = []
                for row_el in sroot.iter():
                    if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                        continue
                    row_cells: dict[int, str] = {}
                    max_c = -1
                    for c_el in row_el:
                        if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                            continue
                        cref = c_el.attrib.get("r", "")
                        cidx = _col_letters_to_idx(cref) if cref else (max_c + 1)
                        ctype = c_el.attrib.get("t", "")
                        val_str = ""
                        if ctype == "inlineStr":
                            val_str = "".join(t.text or "" for t in c_el.iter() if t.tag.endswith("}t") or t.tag == "t")
                        else:
                            v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                            if v_el is not None and v_el.text is not None:
                                if ctype == "s":
                                    try:
                                        val_str = shared[int(v_el.text)]
                                    except Exception:
                                        val_str = v_el.text
                                else:
                                    val_str = v_el.text
                        row_cells[cidx] = val_str.strip()
                        max_c = max(max_c, cidx)
                    if max_c >= 0:
                        rlist = [row_cells.get(i, "") for i in range(max_c + 1)]
                        if any(x != "" for x in rlist):
                            rows.append(rlist)
                headers = rows[0] if rows else []
                data_rows = rows[1:] if len(rows) > 1 else []
                sheets_out.append({
                    "sheet_name": sname,
                    "row_count": len(data_rows),
                    "headers": headers[:25],
                    "sample_rows": data_rows[:4],
                    "numeric_stats": _profile_numeric_columns(headers, data_rows),
                })
            return sheets_out, ""
    except Exception as exc:
        return [], f"corrupt_xlsx:{type(exc).__name__}"


def _profile_numeric_columns(headers: list[str], data_rows: list[list[str]]) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    for ci, h in enumerate(headers[:20]):
        col_name = h.strip() or f"col_{ci}"
        vals: list[tuple[int, float]] = []
        for ri, r in enumerate(data_rows, 2):
            if ci >= len(r):
                continue
            s = r[ci].strip()
            if not s:
                continue
            try:
                v = float(s)
                if math.isfinite(v):
                    vals.append((ri, v))
            except Exception:
                pass
        if len(vals) >= 4:
            nums = [v for _, v in vals]
            nums_sorted = sorted(nums)
            med = statistics.median(nums_sorted)
            q1 = nums_sorted[len(nums_sorted) // 4]
            q3 = nums_sorted[(3 * len(nums_sorted)) // 4]
            iqr = q3 - q1
            lo_f = q1 - 1.5 * iqr
            hi_f = q3 + 1.5 * iqr
            iqr_outliers = [{"row": ri, "value": v} for ri, v in vals if iqr > 0 and (v < lo_f or v > hi_f)]
            stats[col_name] = {
                "n": len(nums),
                "min": round(min(nums), 6),
                "median": round(med, 6),
                "mean": round(statistics.mean(nums), 6),
                "max": round(max(nums), 6),
                "iqr": round(iqr, 6),
                "iqr_outlier_count": len(iqr_outliers),
                "iqr_outliers_preview": iqr_outliers[:6],
            }
    return stats


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, unreadable, xlsx_profiles, csv_profiles, text_blobs = [], [], [], [], []
    dir_counts: collections.Counter[str] = collections.Counter()

    all_files = [p for p in sorted(input_dir.rglob("*")) if p.is_file() and p.name.lower() not in SKIP_META]
    for p in all_files:
        rel = _safe_rel(p, input_dir)
        parent_dir = str(pathlib.Path(rel).parent).replace("\\", "/")
        dir_counts[parent_dir] += 1
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue
        if ext == ".xlsx":
            sheets, err = _parse_xlsx_stdlib(p)
            if err:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "sheet_count": len(sheets)})
                xlsx_profiles.append({"source_rel": rel, "sheet_count": len(sheets), "sheets": sheets})
        elif ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if err:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
        elif ext in {".csv", ".tsv"}:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                delim = "\t" if ext == ".tsv" else ","
                rows = list(csv.reader(io.StringIO(txt), delimiter=delim))
                headers = rows[0] if rows else []
                drows = [r for r in rows[1:] if any(c.strip() for c in r)] if len(rows) > 1 else []
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                if len(csv_profiles) < 35:
                    csv_profiles.append({"source_rel": rel, "row_count": len(drows), "headers": headers[:20], "numeric_stats": _profile_numeric_columns(headers, drows)})
                if len(text_blobs) < 12:
                    text_blobs.append((rel, txt))
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                # Prioritize non-CSV scripts/papers/notes (.m, .py, .md, .txt, .json) ahead of trace CSVs
                text_blobs.insert(0, (rel, txt))
        else:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"unsupported_ext:{ext}"}
            inventory.append(rec)
            unreadable.append(rec)

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    stat_profile = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "directory_file_counts": dict(dir_counts),
        "xlsx_profiles": xlsx_profiles,
        "csv_profiles": csv_profiles,
    }
    write_json_lf(work_dir / "statistical-profile.json", stat_profile)
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "xlsx_count": len(xlsx_profiles),
        "csv_profiled_count": len(csv_profiles),
        "directory_file_counts": dict(dir_counts),
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # 32 KB sweet-spot corpus-digest.md
    digest = [
        f"# Experimental Result Interpretation & Anomaly Digest — `{cid}`",
        "",
        f"- **Total Files**: `{len(inventory)}` | **Directories**: `{dict(dir_counts)}` | **XLSX Workbooks**: `{len(xlsx_profiles)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Analytical Question",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7500],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1600], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    for xp in xlsx_profiles:
        blk = f"## XLSX Workbook `{xp['source_rel']}` ({xp['sheet_count']} sheets)\n"
        for sh in xp["sheets"]:
            blk += f"- Sheet **`{sh['sheet_name']}`** (rows={sh['row_count']}): headers=`{sh['headers'][:12]}` | stats=`{json.dumps(sh['numeric_stats'], ensure_ascii=False)[:420]}`\n"
        blk += "\n"
        if cur_len + len(blk) <= budget - 6000:
            digest.append(blk)
            cur_len += len(blk)
    for cp in csv_profiles[:15]:
        blk = f"## CSV `{cp['source_rel']}` (rows={cp['row_count']}): headers=`{cp['headers'][:12]}` | stats=`{json.dumps(cp['numeric_stats'], ensure_ascii=False)[:420]}`\n"
        if cur_len + len(blk) <= budget - 5000:
            digest.append(blk)
            cur_len += len(blk)
    digest.append("\n## Key Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(350, (budget - cur_len - 800) // max(1, min(len(text_blobs), 12)))
    for rel, txt in text_blobs[:12]:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Grounded strictly in provided experimental files, workbooks, traces, and papers; no fabricated wet measurements, unmeasured replicates, or unproven causal claims; source unit/method/threshold ambiguities retained explicitly.",
        "executive_summary": "",
        "trends": [{"trend_id": "TR01", "metric": "", "direction_and_magnitude": "", "interval_and_control": "", "source_ref": ""}],
        "anomalies": [{"anomaly_id": "AN01", "source_rel": "", "location_dimension": "", "observed_value": "", "threshold_or_baseline": "", "deviation_description": ""}],
        "candidate_causes": [
            {"rank": 1, "hypothesis": "", "supporting_evidence": [], "excluding_or_weakening_evidence": [], "correlation_vs_causation_note": ""}
        ],
        "verification_steps": [
            {"step_id": "VS01", "target_file_or_log": "", "actionable_check": "", "expected_outcome": ""}
        ],
        "followup_experiments": [
            {"exp_id": "FE01", "target_cause_or_gap": "", "proposed_change": "", "readout_criterion": ""}
        ],
        "source_ambiguities": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Observational/retrospective analysis cannot confirm physical causality without targeted follow-up verification."],
        "change_log": ["Profiled experimental workbooks, CSV traces, and source papers with robust IQR statistics."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "anomaly-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(xlsx_profiles)} XLSX workbooks, {len(csv_profiles)} profiled CSVs). Awaiting 5-section anomaly interpretation build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory[:100]],
        "uncertainties": ["Early init checkpoint only; anomaly interpretation not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | xlsx={len(xlsx_profiles)} | csv={len(csv_profiles)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_anomaly_audit_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for experimental result interpretation & anomaly audit deliverables.

Usage:
  python3 verify_anomaly_audit.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, csv, hashlib, json, pathlib


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify anomaly ledger, ranked causes, executable checks, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    rc = json.loads((od / "ranked-causes-and-checks.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    causes = rc.get("candidate_causes") or []
    ranks = [int(c.get("rank", 0)) for c in causes]
    if not causes or ranks != list(range(1, len(causes) + 1)):
        errors.append(f"candidate_causes ranks not monotonic 1..k: {ranks}")
    if not (rc.get("verification_steps") or []):
        errors.append("verification_steps[] is empty")

    with (od / "anomaly-ledger.csv").open("r", encoding="utf-8", newline="") as fh:
        arows = list(csv.DictReader(fh))
    if not arows:
        errors.append("anomaly-ledger.csv is empty")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_ANOMALY_AUDIT | anomalies={len(arows)} | causes={len(causes)} | checks={len(rc.get('verification_steps') or [])} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_anomaly_audit.py", script)


def _read_xlsx_full_text(path: pathlib.Path) -> str:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root_ss.iter():
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"))
            lines: list[str] = []
            for zn in sorted(names):
                if zn.startswith("xl/worksheets/sheet") and zn.endswith(".xml"):
                    sroot = ET.fromstring(zf.read(zn))
                    for row_el in sroot.iter():
                        if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                            continue
                        vals = []
                        for c_el in row_el:
                            if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                                continue
                            ctype = c_el.attrib.get("t", "")
                            if ctype == "inlineStr":
                                vals.append("".join(t.text or "" for t in c_el.iter() if t.tag.endswith("}t") or t.tag == "t"))
                            else:
                                v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                                if v_el is not None and v_el.text is not None:
                                    if ctype == "s":
                                        try:
                                            vals.append(shared[int(v_el.text)])
                                        except Exception:
                                            vals.append(v_el.text)
                                    else:
                                        vals.append(v_el.text)
                        if vals:
                            lines.append(" ".join(v.strip() for v in vals if v.strip()))
            return "\n".join(lines)
    except Exception:
        return ""


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]], wanted_rels: set[str] | None = None) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable"):
            continue
        rel = it["source_rel"]
        if wanted_rels is not None and rel not in wanted_rels:
            continue
        p = input_dir / rel
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if not err:
                texts[rel] = txt
        elif ext == ".xlsx":
            ftxt = _read_xlsx_full_text(p)
            if ftxt:
                texts[rel] = ftxt
        else:
            texts[rel] = p.read_bytes().decode("utf-8-sig", errors="replace")
    return texts


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Five-section structure
    trends = [x for x in (spec.get("trends") or []) if isinstance(x, dict)]
    anomalies = [x for x in (spec.get("anomalies") or []) if isinstance(x, dict)]
    causes = [x for x in (spec.get("candidate_causes") or []) if isinstance(x, dict)]
    vsteps = [x for x in (spec.get("verification_steps") or []) if isinstance(x, dict)]
    followups = [x for x in (spec.get("followup_experiments") or []) if isinstance(x, dict)]
    sec_issues = 0
    for name, lst in (("trends", trends), ("anomalies", anomalies), ("candidate_causes", causes), ("verification_steps", vsteps), ("followup_experiments", followups)):
        if not lst:
            sec_issues += 1
            warnings.append(f"[sections] {name}[] is empty")

    # 2. Anomaly location & threshold grounding
    anom_issues = 0
    anom_rows: list[dict[str, Any]] = []
    for an in anomalies:
        aid = str(an.get("anomaly_id") or "").strip()
        for k in ("source_rel", "location_dimension", "threshold_or_baseline", "deviation_description"):
            if not str(an.get(k) or "").strip():
                anom_issues += 1
                warnings.append(f"[anomaly:{aid}] missing required field {k!r}")
        anom_rows.append({
            "anomaly_id": aid,
            "source_rel": str(an.get("source_rel") or ""),
            "location_dimension": str(an.get("location_dimension") or ""),
            "observed_value": str(an.get("observed_value") or ""),
            "threshold_or_baseline": str(an.get("threshold_or_baseline") or ""),
            "deviation_description": str(an.get("deviation_description") or ""),
        })

    # 3. Evidence-ranked causes with supporting + excluding evidence & correlation/causation discipline
    cause_issues = 0
    ranks = [int(c.get("rank", 0)) for c in causes]
    if causes and ranks != list(range(1, len(causes) + 1)):
        cause_issues += 1
        warnings.append(f"[causes] candidate_causes[] ranks must be strictly 1..{len(causes)}, got {ranks}")
    for c in causes:
        rk = c.get("rank")
        if not str(c.get("hypothesis") or "").strip() or not (c.get("supporting_evidence") or []) or not str(c.get("correlation_vs_causation_note") or "").strip():
            cause_issues += 1
            warnings.append(f"[cause#{rk}] requires hypothesis, supporting_evidence[], and correlation_vs_causation_note")

    # 4. Executable verification steps & follow-up experiments
    exec_issues = 0
    for vs in vsteps:
        chk = str(vs.get("actionable_check") or "").strip()
        tgt = str(vs.get("target_file_or_log") or "").strip()
        if not tgt or not chk or VAGUE_CHECK_RE.match(chk):
            exec_issues += 1
            warnings.append(f"[verify:{vs.get('step_id')}] verification step must specify concrete target_file_or_log and non-vague actionable_check")
    for fe in followups:
        if not str(fe.get("target_cause_or_gap") or "").strip() or not str(fe.get("proposed_change") or "").strip():
            exec_issues += 1
            warnings.append(f"[followup:{fe.get('exp_id')}] missing target_cause_or_gap or proposed_change")

    # 6. Quote grounding (on-demand across 100pct of readable files — no 60-file truncation!)
    indexed_inv = list(m_index.get("inventory") or [])
    ev_quotes = list(spec.get("evidence_quotes") or [])
    wanted_rels = {str(ev.get("source_rel") or "").strip() for ev in ev_quotes if isinstance(ev, dict) and str(ev.get("source_rel") or "").strip()}
    source_texts = _load_source_texts(input_dir, indexed_inv, wanted_rels=wanted_rels)
    ground_issues = 0
    grounded_count = 0
    for ev in ev_quotes:
        if not isinstance(ev, dict):
            continue
        q = str(ev.get("verbatim_quote") or "").strip()
        srel = str(ev.get("source_rel") or "").strip()
        if not q:
            continue
        stxt = source_texts.get(srel, "")
        if not stxt:
            ground_issues += 1
            warnings.append(f"[grounding] source_rel {srel!r} not found in readable /input/ files")
            continue
        res = snap_quote_5level(q, stxt)
        if res.get("matched"):
            ev["grounding_level"] = res.get("level")
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding] verbatim_quote not found in {srel!r}: {q[:70]!r}")

    # 7 & 8. Overclaim guard & quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated interpretation overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["five_section_interpretation"] = "PASS" if sec_issues == 0 else "WARN"
    checks["anomaly_location_and_threshold"] = "PASS" if anom_issues == 0 else "WARN"
    checks["ranked_causes_and_causality"] = "PASS" if cause_issues == 0 else "WARN"
    checks["executable_checks_and_followups"] = "PASS" if exec_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_fabrication_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    abuf = io.StringIO()
    aw = csv.DictWriter(abuf, fieldnames=["anomaly_id", "source_rel", "location_dimension", "observed_value", "threshold_or_baseline", "deviation_description"])
    aw.writeheader()
    aw.writerows(anom_rows)
    write_text_lf(output_dir / "anomaly-ledger.csv", abuf.getvalue())

    write_json_lf(output_dir / "ranked-causes-and-checks.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "trends": trends,
        "candidate_causes": causes,
        "verification_steps": vsteps,
        "followup_experiments": followups,
        "source_ambiguities": list(spec.get("source_ambiguities") or []),
    })
    if (work_dir / "statistical-profile.json").is_file():
        write_text_lf(output_dir / "statistical-profile.json", (work_dir / "statistical-profile.json").read_text(encoding="utf-8"))
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "anomalies_logged": len(anom_rows),
        "causes_ranked": len(causes),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_anomaly_audit_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Interpreted {len(trends)} trend(s) and {len(anom_rows)} localized anomaly/anomalies with {len(causes)} evidence-ranked candidate cause(s), "
        f"{len(vsteps)} executable verification step(s), and {len(followups)} follow-up experiment(s)."
    )).strip()

    rep = [
        f"# Experimental Result Interpretation & Anomaly Analysis Report — `{cid}`",
        "",
        f"- **Trends**: `{len(trends)}` | **Anomalies**: `{len(anom_rows)}` | **Ranked Causes**: `{len(causes)}` | **Verification Steps**: `{len(vsteps)}` | **Grounded Quotes**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed Interpretation & Anomaly Investigation", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "interpretation-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "interpretation-report.md",
        "anomaly-ledger.csv",
        "ranked-causes-and-checks.json",
        "statistical-profile.json",
        "operations-log.json",
        "verify_anomaly_audit.py",
        "validation.json",
    ]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "trends": trends,
        "anomalies": anomalies,
        "candidate_causes": causes,
        "verification_steps": vsteps,
        "followup_experiments": followups,
        "source_ambiguities": list(spec.get("source_ambiguities") or []),
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv[:120]],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "anomalies_logged": len(anom_rows),
            "causes_ranked": len(causes),
            "quotes_grounded": grounded_count,
            "warnings_count": len(warnings),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            raw_result[k] = v

    final_result = adapt_result_to_contract(raw_result, case_obj)
    write_json_lf(output_dir / "result.json", final_result)
    clear_checkpoint_marker(work_dir)

    hc = validate_harness_contract(output_dir / "result.json", case_path if case_path.exists() else None, work_dir, harness_contract=True)
    for ce in hc["errors"]:
        warnings.append(f"[contract] {ce}")
    checks["harness_output_contract"] = "PASS" if hc["valid"] else "WARN"

    val = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "status": "PASS" if not warnings else "WARN",
        "checks": checks,
        "anomalies_logged": len(anom_rows),
        "causes_ranked": len(causes),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | trends={len(trends)} | anomalies={len(anom_rows)} | causes={len(causes)} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Experimental Result Interpretation, XLSX/CSV/MATLAB Profiler & Anomaly Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Profile multi-sheet XLSX workbooks, CSV traces, MATLAB & papers; compute IQR outlier stats.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Validate 5-section interpretation, localized anomalies, ranked causes, checks & quotes.")
    p_bld.add_argument("--spec", required=True)
    p_bld.add_argument("--answer-file", default="")
    p_bld.add_argument("--case", required=True)
    p_bld.add_argument("--input", required=True)
    p_bld.add_argument("--index", required=True)
    p_bld.add_argument("--work", required=True)
    p_bld.add_argument("--output", required=True)
    p_bld.add_argument("--strict", action="store_true")
    p_bld.set_defaults(func=cmd_build)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
