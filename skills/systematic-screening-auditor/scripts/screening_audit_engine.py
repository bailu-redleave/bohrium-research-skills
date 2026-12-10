#!/usr/bin/env python3
"""Systematic Literature Search, PRISMA Count-Closure & Dual-Reviewer Screening Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` bibliographic exports (CSV/TSV/JSON/JSONL/BibTeX/RIS/MD/TXT/PDF),
     computes canonical dedup keys (`doi:` > `arxiv:` > normalized title > `file:`), clusters duplicates,
     explicitly flags labelled synthetic fixtures (e.g., `search09`), dumps 32 KB `corpus-digest.md` +
     `records-inventory.csv` + `screening-spec.starter.json`, and saves an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic systematic-screening guardrails:
     (1) Versioned search protocol & criteria dictionary (`protocol_config` with `criteria_version`,
         databases/snapshot scope, search query, date bounds, and coded `exclusion_reason_codes[]`),
     (2) 100pct all-record screening disposition accounting (`included`, `excluded`, `duplicate_merged`,
         `pending_human_confirmation`, `unreadable_quarantined`) with mandatory coded exclusion
         reason (`reason_code` in defined protocol dictionary — forbids vague "irrelevant"),
     (3) Deterministic PRISMA count-closure verification:
         `identified - duplicates_removed == screened == included + excluded + pending_human_confirmation`,
     (4) Duplicate-cluster anti-double-inclusion check (preprint/journal/multi-export copies cannot
         both be marked `included`),
     (5) Dual-reviewer independent labeling (`reviewer_a`, `reviewer_b`) + mandatory `arbitration_log[]`
         whenever reviewers disagree (never silently averages or drops disputes),
     (6) 5-level lossless quote grounding (`snap_quote_5level`) anchoring screening evidence snippets
         verbatim to `/input/` titles/abstracts/texts,
     (7) Clause-level negation-aware overclaim guard (no live database search, global recall, or
         fabricated human expert review panel),
     (8) Unreadable/corrupt file quarantine honesty,
     (9) Pure-backend deliverables: `prisma-flow.json`, `screening-decisions.csv`, `arbitration-log.csv`,
         `operations-log.json`, `screening-report.md`, standalone `verify_prisma_screening.py`,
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
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".ris", ".xml", ".yaml", ".yml"}
VALID_DECISIONS = {"included", "excluded", "duplicate_merged", "pending_human_confirmation", "unreadable_quarantined"}
VAGUE_REASON_RE = re.compile(r"^\s*(?:irrelevant|not\s+relevant|off[- ]topic|不相关|无关)\s*\.?\s*$", re.I)

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\b(?:arXiv:)?(\d{4}\.\d{4,5})(?:v\d+)?\b", re.I)
FIXTURE_HINT_RE = re.compile(r"(?:search09|synthetic|fixture|mock_conflict|dup_export)", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+(?:remote\s+)?database\s+(?:search|query|access|coverage)\b"
    r"|\bglobal\s+recall\s+(?:achieved|verified|guaranteed|100%)\b"
    r"|\bhuman\s+expert\s+(?:review|panel)\s+(?:completed|verified|approved)\b"
    r"|已实时联网检索|实现全球全量召回|已完成双人人工专家终审"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|未进行|非实时|绝不|不做",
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


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


def _canonical_key(doi: str, arxiv_id: str, title: str, fallback: str) -> str:
    if doi:
        return f"doi:{doi.strip().lower().rstrip('.,;)')}"
    if arxiv_id:
        return f"arxiv:{re.sub(r'v\d+$', '', arxiv_id.strip().lower())}"
    nt = _norm_title(title)
    if len(nt) >= 12:
        return f"title:{nt[:80]}"
    return f"file:{fallback.lower()}"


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


def _extract_records(path: pathlib.Path, rel: str, raw_text: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    is_fix = bool(FIXTURE_HINT_RE.search(rel))
    records: list[dict[str, Any]] = []

    def _from_dict(idx: int, obj: dict[str, Any]) -> dict[str, Any]:
        rid = str(obj.get("record_id") or obj.get("paper_id") or obj.get("id") or f"{path.stem}#{idx}").strip()
        title = str(obj.get("title") or obj.get("paper_title") or obj.get("name") or "").strip()
        blob = json.dumps(obj, ensure_ascii=False)
        doi = str(obj.get("doi") or obj.get("DOI") or "").strip()
        if not doi:
            m = DOI_RE.search(blob)
            doi = m.group(1) if m else ""
        arx = str(obj.get("arxiv_id") or obj.get("arxiv") or "").strip()
        if not arx:
            m = ARXIV_RE.search(blob)
            arx = m.group(1) if m else ""
        fix = is_fix or bool(obj.get("is_fixture")) or bool(FIXTURE_HINT_RE.search(blob[:300]))
        return {
            "record_id": rid,
            "source_rel": rel,
            "title": title or path.stem,
            "doi": doi,
            "arxiv_id": arx,
            "year": str(obj.get("year") or obj.get("pub_year") or "").strip()[:10],
            "canonical_key": _canonical_key(doi, arx, title, f"{rel}#{idx}"),
            "is_synthetic_fixture": fix,
            "excerpt": str(obj.get("abstract") or obj.get("snippet") or obj.get("opinion") or "")[:400],
        }

    if ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delim))
        if rows and any(k and k.lower() in {"title", "doi", "record_id", "paper_id", "abstract"} for k in rows[0].keys()):
            for i, row in enumerate(rows, 1):
                records.append(_from_dict(i, {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}))
            return records

    if ext == ".jsonl":
        for i, ln in enumerate(raw_text.splitlines(), 1):
            if ln.strip():
                try:
                    obj = json.loads(ln)
                    if isinstance(obj, dict):
                        records.append(_from_dict(i, obj))
                except Exception:
                    pass
        if records:
            return records

    if ext == ".json":
        try:
            obj = json.loads(raw_text)
            items = obj if isinstance(obj, list) else next((obj[k] for k in ("records", "papers", "items", "results", "entries", "documents") if isinstance(obj, dict) and isinstance(obj.get(k), list)), None)
            if isinstance(items, list) and items and isinstance(items[0], dict):
                for i, it in enumerate(items, 1):
                    if isinstance(it, dict):
                        records.append(_from_dict(i, it))
                return records
        except Exception:
            pass

    first_ln = next((ln.strip().lstrip("#").strip() for ln in raw_text.splitlines() if ln.strip()), path.stem)
    doi_m = DOI_RE.search(raw_text[:4000])
    arx_m = ARXIV_RE.search(raw_text[:4000])
    records.append({
        "record_id": path.stem,
        "source_rel": rel,
        "title": first_ln[:180],
        "doi": doi_m.group(1) if doi_m else "",
        "arxiv_id": arx_m.group(1) if arx_m else "",
        "year": "",
        "canonical_key": _canonical_key(doi_m.group(1) if doi_m else "", arx_m.group(1) if arx_m else "", first_ln, rel),
        "is_synthetic_fixture": is_fix or bool(FIXTURE_HINT_RE.search(raw_text[:400])),
        "excerpt": re.sub(r"\s+", " ", raw_text[:400]).strip(),
    })
    return records


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, all_records, unreadable, text_blobs = [], [], [], []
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
            all_records.extend(_extract_records(p, rel, txt))

    ck_map: dict[str, list[int]] = collections.defaultdict(list)
    for i, r in enumerate(all_records):
        ck_map[r["canonical_key"]].append(i)
    dup_clusters = []
    dnum = 0
    for ck, idxs in sorted(ck_map.items()):
        if len(idxs) > 1:
            dnum += 1
            gid = f"DUP_{dnum:02d}"
            for i in idxs:
                all_records[i]["duplicate_group"] = gid
            dup_clusters.append({"duplicate_group": gid, "canonical_key": ck, "record_ids": [all_records[i]["record_id"] for i in idxs]})
        else:
            all_records[idxs[0]]["duplicate_group"] = ""

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "records_count": len(all_records),
        "duplicate_clusters_count": len(dup_clusters),
        "inventory": inventory,
        "records": all_records,
        "duplicate_clusters": dup_clusters,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["record_id", "source_rel", "canonical_key", "duplicate_group", "is_synthetic_fixture", "year", "title"])
    w.writeheader()
    for r in all_records:
        w.writerow({k: r.get(k, "") for k in w.fieldnames})
    write_text_lf(work_dir / "records-inventory.csv", buf.getvalue())

    digest = [
        f"# Systematic Search & PRISMA Screening Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Records**: `{len(all_records)}` | **Duplicate Clusters**: `{len(dup_clusters)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Screening Protocol",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])
    if dup_clusters:
        digest.extend(["## Auto-Detected Duplicate Clusters", "```json", json.dumps(dup_clusters, ensure_ascii=False, indent=2)[:2400], "```", ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## All Records to Screen\n")
    for r in all_records:
        ln = f"- `{r['record_id']}` (`{r['source_rel']}` | key=`{r['canonical_key']}` | dup=`{r['duplicate_group'] or '-'}` | fix=`{r['is_synthetic_fixture']}`): **{r['title'][:100]}**"
        if cur_len + len(ln) + 1 <= budget - 8000:
            digest.append(ln)
            cur_len += len(ln) + 1
    digest.append("\n## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(450, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Finite local input snapshot only; no live database search, global recall, or fabricated human review is claimed. Labelled synthetic fixtures (e.g., search09) are treated as input fixtures, not expected answers.",
        "executive_summary": "",
        "protocol_config": {
            "criteria_version": "v1.0",
            "search_query": "",
            "snapshot_sources": [],
            "date_window": "",
            "inclusion_criteria": [],
            "exclusion_reason_codes": {
                "EX_POP": "Wrong study population or material system",
                "EX_INT": "Wrong intervention or methodology",
                "EX_OUT": "Missing target outcome metric",
                "EX_DESIGN": "Non-primary study design (commentary/editorial)",
                "EX_LANG": "Language outside protocol scope",
                "EX_DUP": "Exact or cross-version duplicate record",
                "EX_NO_DATA": "Insufficient abstract or corrupt record",
            },
        },
        "screening_decisions": [
            {
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "reviewer_a": "included",
                "reviewer_b": "included",
                "final_decision": "included",
                "reason_code": "",
                "evidence_quote": "",
                "rationale": "",
            }
            for r in all_records
        ],
        "arbitration_log": [],
        "prisma_counts_reported": {"identified": len(all_records), "duplicates_removed": 0, "screened": len(all_records), "included": 0, "excluded": 0, "pending_human_confirmation": 0},
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Final inclusion/exclusion requires human researcher sign-off on borderline records."],
        "change_log": ["Inventoried all bibliographic records, clustered duplicates, and initialized PRISMA screening spec."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "screening-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(all_records)} records, {len(dup_clusters)} duplicate clusters). Awaiting PRISMA screening build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; systematic screening not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | records={len(all_records)} | dup_clusters={len(dup_clusters)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_prisma_screening_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent PRISMA count-closure & dual-reviewer screening verification CLI.

Usage:
  python3 verify_prisma_screening.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify PRISMA count closure, dual-reviewer arbitration log, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    pf = json.loads((od / "prisma-flow.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    c = pf.get("computed_counts") or {}
    if c.get("identified", 0) - c.get("duplicates_removed", 0) - c.get("unreadable_quarantined", 0) != c.get("screened", -1):
        errors.append(f"PRISMA Stage 1 count closure failed: {c}")
    if c.get("screened", 0) != c.get("included", 0) + c.get("excluded", 0) + c.get("pending_human_confirmation", 0):
        errors.append(f"PRISMA Stage 2 count closure failed: {c}")

    with (od / "screening-decisions.csv").open("r", encoding="utf-8", newline="") as fh:
        srows = list(csv.DictReader(fh))
    if len(srows) < int(ops.get("records_total", 0)):
        errors.append(f"screening-decisions.csv incomplete: {len(srows)} < {ops.get('records_total')}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_PRISMA_SCREENING | identified={c.get('identified')} | screened={c.get('screened')} | included={c.get('included')} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_prisma_screening.py", script)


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

    # 1. Versioned protocol & coded reason dictionary
    pcfg = spec.get("protocol_config") if isinstance(spec.get("protocol_config"), dict) else {}
    reason_dict = pcfg.get("exclusion_reason_codes") if isinstance(pcfg.get("exclusion_reason_codes"), dict) else {}
    proto_issues = 0
    if not str(pcfg.get("criteria_version") or "").strip() or not str(pcfg.get("search_query") or "").strip() or not reason_dict:
        proto_issues += 1
        warnings.append("[protocol] protocol_config requires criteria_version, search_query, and exclusion_reason_codes{}")

    # 2, 5, 6. 100% screening, coded exclusion reasons, dual-reviewer conflict arbitration, quote grounding
    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)

    decisions = [d for d in (spec.get("screening_decisions") or []) if isinstance(d, dict)]
    arb_log = [a for a in (spec.get("arbitration_log") or []) if isinstance(a, dict)]
    arb_by_rid = {str(a.get("record_id") or ""): a for a in arb_log}

    by_rid: dict[str, dict[str, Any]] = {}
    by_rel: dict[str, dict[str, Any]] = {}
    screen_issues = 0
    arb_issues = 0
    ground_issues = 0
    grounded_count = 0

    for d in decisions:
        rid = str(d.get("record_id") or "").strip()
        fdec = str(d.get("final_decision") or "").strip().lower()
        rat = str(d.get("rationale") or "").strip()
        rcode = str(d.get("reason_code") or "").strip()
        if fdec not in VALID_DECISIONS:
            screen_issues += 1
            warnings.append(f"[screening:{rid}] invalid final_decision {fdec!r}")
        if not rat or VAGUE_REASON_RE.match(rat):
            screen_issues += 1
            warnings.append(f"[screening:{rid}] missing or vague rationale {rat!r}")
        if fdec == "excluded" and rcode not in reason_dict:
            screen_issues += 1
            warnings.append(f"[screening:{rid}] excluded record must carry a valid reason_code from protocol_config.exclusion_reason_codes (got {rcode!r})")

        rev_a = str(d.get("reviewer_a") or "").strip().lower()
        rev_b = str(d.get("reviewer_b") or "").strip().lower()
        if rev_a and rev_b and rev_a != rev_b:
            arb = arb_by_rid.get(rid)
            if not arb or not str(arb.get("arbitration_rationale") or "").strip():
                arb_issues += 1
                warnings.append(f"[arbitration:{rid}] reviewer_a ({rev_a}) != reviewer_b ({rev_b}) missing explicit arbitration_log[] entry")

        q = str(d.get("evidence_quote") or "").strip()
        srel = str(d.get("source_rel") or "").strip()
        if q and srel:
            stxt = source_texts.get(srel, "")
            if not stxt:
                ground_issues += 1
                warnings.append(f"[grounding:{rid}] source_rel {srel!r} not found")
            else:
                res = snap_quote_5level(q, stxt)
                if res.get("matched"):
                    if res.get("snapped_quote"):
                        d["evidence_quote"] = res["snapped_quote"]
                    grounded_count += 1
                else:
                    ground_issues += 1
                    warnings.append(f"[grounding:{rid}] evidence_quote not found in {srel!r}: {q[:65]!r}")

        if rid:
            by_rid[rid] = d
        if srel:
            by_rel[srel] = d

    indexed_records = list(m_index.get("records") or [])
    rel_counts = collections.Counter(r["source_rel"] for r in indexed_records)
    unscreened: list[str] = []
    srows: list[dict[str, Any]] = []
    for r in indexed_records:
        d = by_rid.get(r["record_id"])
        if d is None and rel_counts[r["source_rel"]] == 1:
            d = by_rel.get(r["source_rel"])
        if d is None:
            unscreened.append(r["record_id"])
            srows.append({"record_id": r["record_id"], "source_rel": r["source_rel"], "canonical_key": r["canonical_key"], "duplicate_group": r.get("duplicate_group", ""), "reviewer_a": "", "reviewer_b": "", "final_decision": "UNSCREENED", "reason_code": "", "rationale": ""})
        else:
            srows.append({
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "canonical_key": r["canonical_key"],
                "duplicate_group": r.get("duplicate_group", ""),
                "reviewer_a": str(d.get("reviewer_a") or ""),
                "reviewer_b": str(d.get("reviewer_b") or ""),
                "final_decision": str(d.get("final_decision") or "").lower(),
                "reason_code": str(d.get("reason_code") or ""),
                "rationale": str(d.get("rationale") or ""),
            })
    if unscreened:
        screen_issues += len(unscreened)
        warnings.append(f"[screening] {len(unscreened)} record(s) omitted from screening_decisions[]: {unscreened[:10]}")

    # 3. Deterministic PRISMA count-closure verification
    cnt = collections.Counter(r["final_decision"] for r in srows)
    identified = len(srows)
    dups_rm = cnt["duplicate_merged"]
    unr_q = cnt["unreadable_quarantined"]
    screened = identified - dups_rm - unr_q
    comp_prisma = {
        "identified": identified,
        "duplicates_removed": dups_rm,
        "unreadable_quarantined": unr_q,
        "screened": screened,
        "included": cnt["included"],
        "excluded": cnt["excluded"],
        "pending_human_confirmation": cnt["pending_human_confirmation"],
    }
    prisma_issues = 0
    if screened != cnt["included"] + cnt["excluded"] + cnt["pending_human_confirmation"]:
        prisma_issues += 1
        warnings.append(f"[prisma] Stage 2 count closure mismatch: screened={screened} != inc+exc+pending")
    rep_p = spec.get("prisma_counts_reported") if isinstance(spec.get("prisma_counts_reported"), dict) else {}
    for pk in ("identified", "duplicates_removed", "screened", "included", "excluded", "pending_human_confirmation"):
        if pk in rep_p and int(rep_p[pk]) != comp_prisma[pk]:
            prisma_issues += 1
            warnings.append(f"[prisma] reported {pk}={rep_p[pk]} != computed {comp_prisma[pk]}")

    # 4. Duplicate cluster anti-double-inclusion
    dup_issues = 0
    for dc in m_index.get("duplicate_clusters") or []:
        rids = dc.get("record_ids") or []
        disps = [str((by_rid.get(rid) or {}).get("final_decision") or "").lower() for rid in rids]
        if len(rids) > 1 and disps.count("included") > 1:
            dup_issues += 1
            warnings.append(f"[duplicates:{dc['duplicate_group']}] multiple copies marked 'included' without duplicate_merged: {rids}")

    # 7 & 8. Overclaim & unreadable quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated screening overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["versioned_protocol_and_reason_codes"] = "PASS" if proto_issues == 0 else "WARN"
    checks["all_record_coded_screening"] = "PASS" if screen_issues == 0 else "WARN"
    checks["prisma_count_closure_exact"] = "PASS" if prisma_issues == 0 else "WARN"
    checks["duplicate_cluster_integrity"] = "PASS" if dup_issues == 0 else "WARN"
    checks["dual_reviewer_arbitration"] = "PASS" if arb_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_scope_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    sbuf = io.StringIO()
    sw = csv.DictWriter(sbuf, fieldnames=["record_id", "source_rel", "canonical_key", "duplicate_group", "reviewer_a", "reviewer_b", "final_decision", "reason_code", "rationale"])
    sw.writeheader()
    sw.writerows(srows)
    write_text_lf(output_dir / "screening-decisions.csv", sbuf.getvalue())

    abuf = io.StringIO()
    aw = csv.DictWriter(abuf, fieldnames=["record_id", "conflict_type", "reviewer_a", "reviewer_b", "final_decision", "arbitration_rationale"])
    aw.writeheader()
    for a in arb_log:
        aw.writerow({k: str(a.get(k) or "") for k in aw.fieldnames})
    write_text_lf(output_dir / "arbitration-log.csv", abuf.getvalue())

    write_json_lf(output_dir / "prisma-flow.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "criteria_version": pcfg.get("criteria_version", "v1.0"),
        "computed_counts": comp_prisma,
        "reported_counts": rep_p,
        "exclusion_by_code": dict(collections.Counter(r["reason_code"] for r in srows if r["final_decision"] == "excluded")),
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "records_total": len(indexed_records),
        "prisma_counts": comp_prisma,
        "arbitrations_logged": len(arb_log),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_prisma_screening_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Completed PRISMA closed-loop screening ({pcfg.get('criteria_version', 'v1.0')}): identified={identified}, "
        f"duplicates_removed={dups_rm}, screened={screened}, included={cnt['included']}, excluded={cnt['excluded']}, "
        f"pending_human={cnt['pending_human_confirmation']}, arbitrations={len(arb_log)}."
    )).strip()

    rep = [
        f"# Systematic Literature Search & PRISMA Screening Report — `{cid}`",
        "",
        f"- **Protocol Version**: `{pcfg.get('criteria_version', 'v1.0')}` | **PRISMA Counts**: `{comp_prisma}` | **Arbitrations**: `{len(arb_log)}` | **Grounded Quotes**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed PRISMA Screening & Arbitration Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "screening-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "screening-report.md",
        "screening-decisions.csv",
        "arbitration-log.csv",
        "prisma-flow.json",
        "operations-log.json",
        "verify_prisma_screening.py",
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
        "protocol_config": pcfg,
        "prisma_counts": comp_prisma,
        "screening_decisions": decisions,
        "arbitration_log": arb_log,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "records_screened": len(srows),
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
        "prisma_counts": comp_prisma,
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | id={identified} | dup={dups_rm} | inc={cnt['included']} | exc={cnt['excluded']} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Systematic Literature Search, PRISMA Closure & Dual-Reviewer Screening Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory all records, cluster duplicates & fixtures, dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify PRISMA count closure, coded exclusion reasons, dual-reviewer arbitration & quotes.")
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
