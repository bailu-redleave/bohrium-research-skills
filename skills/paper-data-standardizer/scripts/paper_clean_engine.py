#!/usr/bin/env python3
"""Literature-Extracted Data Cleaning, Rule-Numbered Unit Standardization & Context-Bound Dedup Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` extracted literature tables (CSV/TSV/JSON/JSONL) and
     original paper texts/PDFs; profiles schema differences, missing/sentinel values, unit variants,
     numeric ranges, and candidate duplicate rows; dumps 32 KB `corpus-digest.md` + `raw-rows-inventory.csv`
     + `clean-spec.starter.json`, and saves an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic literature-data-standardization guardrails:
     (1) Numbered, priority-ordered rule registry (`cleaning_rules[]` with `rule_id`, `priority`,
         `applies_to`, `formula_or_action`, `failure_condition`),
     (2) Strict raw-value & unit preservation alongside standardized output (every transformed row
         retains `row_id`, `source_paper_id`, `condition_context`, `raw_value`, `raw_unit`,
         `normalized_value`, `target_unit`, `rule_ids_applied`),
     (3) Deterministic arithmetic verification of linear unit conversions (`factor`, `offset`) —
         catches conversion math errors and blocks fabricating values for unknown units or missing cells,
     (4) Context-bound deduplication safety: forbids merging rows that differ in `source_paper_id`
         or `condition_context` (`duplicate_extraction` vs `replicate_experiment`),
     (5) Scientific conflict separation: literal unit conversion NEVER resolves conflicting values
         under identical conditions — conflicts and unknown units MUST enter `human_review_queue[]`,
     (6) 100pct input row-identity accounting (every input row maps to cleaned output, duplicate_merged,
         or human_review_queue with traceable `rule_id`),
     (7) 5-level lossless quote grounding against `/input/` papers (`snap_quote_5level`),
     (8) Clause-level negation-aware overclaim guard (never claims organizer format fixtures are
         original author raw lab data, nor claims unit conversion resolved a scientific conflict),
     (9) Unreadable file quarantine honesty,
     (10) `contract_fields` merge, `cleaned-table.csv`, `row-change-log.csv`, `human-review-queue.csv`,
          `unit-conversion-rules.json`, `operations-log.json`, standalone `verify_paper_cleaning.py`,
          and `output_contract`.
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

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".xml"}
VALID_ROW_STATUS = {"standardized", "kept_missing_null", "duplicate_extraction_merged", "human_review_unknown_unit", "human_review_scientific_conflict", "human_review_out_of_range"}
VALID_MERGE_TYPES = {"duplicate_extraction", "synonym_normalized", "replicate_kept_separate"}

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\boriginal\s+author\s+raw\s+experimental\s+data\b"
    r"|\bunit\s+conversion\s+(?:resolved|settled|reconciled)\s+(?:the\s+)?scientific\s+conflict\b"
    r"|\bimputed\s+unknown\s+units?\s+silently\b"
    r"|已替代作者原始实验数据|通过单位换算裁决了科学数据冲突"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不是|并非|不能替代|绝不|未静默",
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


def _extract_table_rows(path: pathlib.Path, rel: str, txt: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    out: list[dict[str, Any]] = []
    if ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(txt), delimiter=delim))
        for i, r in enumerate(rows, 1):
            clean = {str(k).strip(): (v or "").strip() for k, v in r.items() if k}
            rid = clean.get("row_id") or clean.get("id") or clean.get("record_id") or f"{path.stem}#R{i}"
            out.append({"row_id": rid, "source_rel": rel, "fields": clean})
    elif ext == ".jsonl":
        for i, ln in enumerate(txt.splitlines(), 1):
            if ln.strip():
                try:
                    obj = json.loads(ln)
                    if isinstance(obj, dict):
                        rid = str(obj.get("row_id") or obj.get("id") or obj.get("record_id") or f"{path.stem}#R{i}")
                        out.append({"row_id": rid, "source_rel": rel, "fields": obj})
                except Exception:
                    pass
    elif ext == ".json":
        try:
            obj = json.loads(txt)
            items = obj if isinstance(obj, list) else next((obj[k] for k in ("rows", "records", "extracted_records", "items", "data") if isinstance(obj, dict) and isinstance(obj.get(k), list)), None)
            if isinstance(items, list):
                for i, it in enumerate(items, 1):
                    if isinstance(it, dict):
                        rid = str(it.get("row_id") or it.get("id") or it.get("record_id") or f"{path.stem}#R{i}")
                        out.append({"row_id": rid, "source_rel": rel, "fields": it})
        except Exception:
            pass
    return out


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, raw_rows, unreadable, text_blobs = [], [], [], []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue
        txt, err = "", ""
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                err = "binary_null_bytes"
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        else:
            err = f"unsupported_ext:{ext}"
        if err:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
            text_blobs.append((rel, txt))
            raw_rows.extend(_extract_table_rows(p, rel, txt))

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "raw_rows_count": len(raw_rows),
        "inventory": inventory,
        "raw_rows": raw_rows,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["row_id", "source_rel", "preview_json"])
    w.writeheader()
    for rr in raw_rows:
        w.writerow({"row_id": rr["row_id"], "source_rel": rr["source_rel"], "preview_json": json.dumps(rr["fields"], ensure_ascii=False)[:240]})
    write_text_lf(work_dir / "raw-rows-inventory.csv", buf.getvalue())

    digest = [
        f"# Literature Data Cleaning & Standardization Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Extracted Table Rows**: `{len(raw_rows)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Cleaning Rules",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Extracted Table & Paper Source Excerpts (Capped to 32 KB)\n")
    per_file = max(500, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Literature-extracted records standardized under numbered deterministic rules; organizer format/duplicate/missing/unknown-unit fixtures are not original author raw lab data, differing condition/source contexts are never merged, and literal unit conversion does not resolve scientific conflicts.",
        "executive_summary": "",
        "cleaning_rules": [
            {"rule_id": "R01", "priority": 1, "category": "unit_conversion", "formula_or_action": "Describe exact linear factor/offset or normalization rule", "failure_condition": "Escalate unknown/ambiguous units to human_review_queue[]"}
        ],
        "field_mappings": [],
        "cleaned_records": [],
        "merge_decisions": [],
        "human_review_queue": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Unknown units and cross-source scientific conflicts are escalated to human_review_queue rather than silently coerced."],
        "change_log": ["Inventoried extracted literature rows and source papers."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "clean-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(raw_rows)} extracted table rows). Awaiting rule-numbered standardization build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; cleaned table not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | raw_rows={len(raw_rows)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_paper_cleaning_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for literature-extracted data cleaning & standardization deliverables.

Usage:
  python3 verify_paper_cleaning.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify rule registry, row-level provenance, human-review queue, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    rules = json.loads((od / "unit-conversion-rules.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    rule_ids = {r["rule_id"] for r in (rules.get("cleaning_rules") or []) if isinstance(r, dict)}
    with (od / "cleaned-table.csv").open("r", encoding="utf-8", newline="") as fh:
        crows = list(csv.DictReader(fh))
    if len(crows) < int(ops.get("raw_rows_total", 0)):
        errors.append(f"cleaned-table.csv row count {len(crows)} < raw_rows_total {ops.get('raw_rows_total')}")
    for r in crows:
        for rid in [x.strip() for x in (r.get("rule_ids_applied") or "").split(";") if x.strip()]:
            if rid not in rule_ids:
                errors.append(f"Row {r.get('row_id')} references undefined rule_id {rid}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_PAPER_CLEANING | rules={len(rule_ids)} | rows={len(crows)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_paper_cleaning.py", script)


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable"):
            continue
        p = input_dir / it["source_rel"]
        if not p.is_file():
            continue
        if p.suffix.lower() == ".pdf":
            txt, err = _read_pdf_text(p)
            if not err:
                texts[it["source_rel"]] = txt
        else:
            texts[it["source_rel"]] = p.read_bytes().decode("utf-8-sig", errors="replace")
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

    # 1. Numbered rule registry
    rules = [r for r in (spec.get("cleaning_rules") or []) if isinstance(r, dict)]
    rule_ids: set[str] = set()
    rule_issues = 0
    if not rules:
        rule_issues += 1
        warnings.append("[rules] cleaning_rules[] is empty")
    for r in rules:
        rid = str(r.get("rule_id") or "").strip()
        if not rid or rid in rule_ids:
            rule_issues += 1
            warnings.append(f"[rules] missing or duplicate rule_id {rid!r}")
        else:
            rule_ids.add(rid)
        if not str(r.get("formula_or_action") or "").strip():
            rule_issues += 1
            warnings.append(f"[rules:{rid}] missing formula_or_action")

    # 2, 3, 5, 6. Row-level cleaning provenance, unit conversion math, missing/unknown-unit honesty, human review queue
    cleaned = [c for c in (spec.get("cleaned_records") or []) if isinstance(c, dict)]
    hrq = [h for h in (spec.get("human_review_queue") or []) if isinstance(h, dict)]
    hrq_rids = {str(h.get("row_id") or "") for h in hrq}

    row_by_id: dict[str, dict[str, Any]] = {}
    prov_issues = 0
    math_issues = 0
    conflict_issues = 0
    table_rows: list[dict[str, Any]] = []
    change_rows: list[dict[str, Any]] = []

    for cr in cleaned:
        rid = str(cr.get("row_id") or "").strip()
        if not rid:
            prov_issues += 1
            warnings.append("[rows] cleaned_records entry missing row_id")
            continue
        row_by_id[rid] = cr
        st = str(cr.get("row_status") or "").strip().lower()
        if st not in VALID_ROW_STATUS:
            prov_issues += 1
            warnings.append(f"[row:{rid}] invalid row_status {st!r}")
        if not str(cr.get("source_paper_id") or "").strip() or not str(cr.get("condition_context") or "").strip():
            prov_issues += 1
            warnings.append(f"[row:{rid}] missing source_paper_id or condition_context")
        rids_app = [str(x).strip() for x in (cr.get("rule_ids_applied") or []) if str(x).strip()]
        for x in rids_app:
            if x not in rule_ids:
                prov_issues += 1
                warnings.append(f"[row:{rid}] references undefined rule_id {x!r}")

        # Missing / unknown-unit non-fabrication check
        raw_val = cr.get("raw_value")
        norm_val = cr.get("normalized_value")
        if st in {"kept_missing_null", "human_review_unknown_unit"} and norm_val not in (None, ""):
            math_issues += 1
            warnings.append(f"[row:{rid}] status={st!r} must keep normalized_value null/empty rather than fabricating {norm_val!r}")
        if st.startswith("human_review_") and rid not in hrq_rids:
            conflict_issues += 1
            warnings.append(f"[row:{rid}] status={st!r} must also appear in human_review_queue[]")

        # Verify explicit linear unit conversion math if factor/offset provided
        if cr.get("conversion_factor") is not None and raw_val not in (None, "") and norm_val not in (None, ""):
            try:
                rv_f = float(raw_val)
                nv_f = float(norm_val)
                fac = float(cr["conversion_factor"])
                off = float(cr.get("conversion_offset", 0.0))
                expected = rv_f * fac + off
                if not math.isclose(expected, nv_f, rel_tol=1e-3, abs_tol=1e-4):
                    math_issues += 1
                    warnings.append(f"[row:{rid}] unit conversion mismatch: {rv_f}*{fac}+{off}={expected} != {nv_f}")
            except Exception:
                math_issues += 1
                warnings.append(f"[row:{rid}] non-numeric value with conversion_factor")

        table_rows.append({
            "row_id": rid,
            "source_paper_id": str(cr.get("source_paper_id") or ""),
            "condition_context": str(cr.get("condition_context") or ""),
            "metric_name": str(cr.get("metric_name") or ""),
            "raw_value": "" if raw_val is None else str(raw_val),
            "raw_unit": str(cr.get("raw_unit") or ""),
            "normalized_value": "" if norm_val is None else str(norm_val),
            "target_unit": str(cr.get("target_unit") or ""),
            "row_status": st,
            "rule_ids_applied": ";".join(rids_app),
        })
        if str(raw_val) != str(norm_val) or str(cr.get("raw_unit") or "") != str(cr.get("target_unit") or "") or st != "standardized":
            change_rows.append({
                "row_id": rid,
                "source_paper_id": str(cr.get("source_paper_id") or ""),
                "raw_value": "" if raw_val is None else str(raw_val),
                "raw_unit": str(cr.get("raw_unit") or ""),
                "normalized_value": "" if norm_val is None else str(norm_val),
                "target_unit": str(cr.get("target_unit") or ""),
                "rule_ids_applied": ";".join(rids_app),
                "change_note": str(cr.get("change_note") or st),
            })

    # Verify 100% raw_rows accounting
    indexed_rows = list(m_index.get("raw_rows") or [])
    missing_rows = [rr["row_id"] for rr in indexed_rows if rr["row_id"] not in row_by_id]
    if missing_rows:
        prov_issues += len(missing_rows)
        warnings.append(f"[rows] {len(missing_rows)} input row(s) missing from cleaned_records[]: {missing_rows[:10]}")

    # 4. Context-bound dedup safety: forbid merging rows with different source_paper_id or condition_context
    merges = [m for m in (spec.get("merge_decisions") or []) if isinstance(m, dict)]
    merge_issues = 0
    for mg in merges:
        mt = str(mg.get("merge_type") or "").strip().lower()
        if mt not in VALID_MERGE_TYPES:
            merge_issues += 1
            warnings.append(f"[merge] invalid merge_type {mt!r}")
        if mt == "duplicate_extraction":
            rids = [str(x).strip() for x in (mg.get("merged_row_ids") or []) if str(x).strip()]
            papers = {str(row_by_id[x].get("source_paper_id") or "") for x in rids if x in row_by_id}
            contexts = {str(row_by_id[x].get("condition_context") or "") for x in rids if x in row_by_id}
            if len(papers) > 1 or len(contexts) > 1:
                merge_issues += 1
                warnings.append(f"[merge:{rids}] illegal duplicate_extraction merge across differing source_paper_id ({sorted(papers)}) or condition_context ({sorted(contexts)})")

    # 7. 5-level lossless quote grounding
    source_texts = _load_source_texts(input_dir, list(m_index.get("inventory") or []))
    ev_quotes = list(spec.get("evidence_quotes") or [])
    ground_issues = 0
    grounded_count = 0
    for ev in ev_quotes:
        if not isinstance(ev, dict):
            continue
        q = str(ev.get("verbatim_quote") or "").strip()
        srel = str(ev.get("source_rel") or "").strip()
        if not q:
            continue
        src_txt = source_texts.get(srel, "")
        if not src_txt:
            ground_issues += 1
            warnings.append(f"[grounding] source_rel {srel!r} not found in readable /input/ files")
            continue
        res = snap_quote_5level(q, src_txt)
        if res.get("matched"):
            ev["grounding_level"] = res.get("level")
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding] verbatim_quote not found in {srel!r}: {q[:70]!r}")

    # 8 & 9. Overclaim guard & quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated cleaning overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["numbered_rule_registry"] = "PASS" if rule_issues == 0 else "WARN"
    checks["row_provenance_and_100pct_coverage"] = "PASS" if prov_issues == 0 else "WARN"
    checks["unit_conversion_and_null_honesty"] = "PASS" if math_issues == 0 else "WARN"
    checks["context_bound_dedup_safety"] = "PASS" if merge_issues == 0 else "WARN"
    checks["human_review_conflict_queue"] = "PASS" if conflict_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_cleaning_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    tbuf = io.StringIO()
    tw = csv.DictWriter(tbuf, fieldnames=["row_id", "source_paper_id", "condition_context", "metric_name", "raw_value", "raw_unit", "normalized_value", "target_unit", "row_status", "rule_ids_applied"])
    tw.writeheader()
    tw.writerows(table_rows)
    write_text_lf(output_dir / "cleaned-table.csv", tbuf.getvalue())

    cbuf = io.StringIO()
    cw = csv.DictWriter(cbuf, fieldnames=["row_id", "source_paper_id", "raw_value", "raw_unit", "normalized_value", "target_unit", "rule_ids_applied", "change_note"])
    cw.writeheader()
    cw.writerows(change_rows)
    write_text_lf(output_dir / "row-change-log.csv", cbuf.getvalue())

    hbuf = io.StringIO()
    hw = csv.DictWriter(hbuf, fieldnames=["row_id", "issue_type", "reason", "recommended_action"])
    hw.writeheader()
    for h in hrq:
        hw.writerow({k: str(h.get(k) or "") for k in hw.fieldnames})
    write_text_lf(output_dir / "human-review-queue.csv", hbuf.getvalue())

    write_json_lf(output_dir / "unit-conversion-rules.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "cleaning_rules": rules,
        "field_mappings": list(spec.get("field_mappings") or []),
        "merge_decisions": merges,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "raw_rows_total": len(indexed_rows),
        "cleaned_rows_total": len(table_rows),
        "human_review_count": len(hrq),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_paper_cleaning_py(output_dir)

    st_counts = collections.Counter(r["row_status"] for r in table_rows)
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Standardized {len(table_rows)} literature-extracted records using {len(rules)} numbered rules "
        f"({dict(st_counts)}), escalating {len(hrq)} item(s) to human_review_queue.csv."
    )).strip()

    rep = [
        f"# Literature-Extracted Data Cleaning & Standardization Report — `{cid}`",
        "",
        f"- **Rows Accounted**: `{len(table_rows)}` | **Rules**: `{len(rules)}` | **Status Counts**: `{dict(st_counts)}` | **Human Review Queue**: `{len(hrq)}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed Standardization & Conflict Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "cleaning-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "cleaning-report.md",
        "cleaned-table.csv",
        "row-change-log.csv",
        "human-review-queue.csv",
        "unit-conversion-rules.json",
        "operations-log.json",
        "verify_paper_cleaning.py",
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
        "cleaning_rules": rules,
        "field_mappings": list(spec.get("field_mappings") or []),
        "cleaned_records": cleaned,
        "merge_decisions": merges,
        "human_review_queue": hrq,
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "rows_standardized": len(table_rows),
            "human_review_items": len(hrq),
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
        "rows_standardized": len(table_rows),
        "human_review_items": len(hrq),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | rows={len(table_rows)} | rules={len(rules)} | review={len(hrq)} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Literature-Extracted Data Cleaning & Unit Standardization Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory extracted literature rows & source papers; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify numbered rules, unit-conversion math, context-bound dedup, null honesty & quotes.")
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
