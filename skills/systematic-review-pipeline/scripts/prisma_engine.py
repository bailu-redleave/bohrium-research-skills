#!/usr/bin/env python3
"""PRISMA-Grade Systematic Literature Review & Two-Stage Audit Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) executing
an end-to-end reproducible systematic review workflow on finite multi-source corpora:
  1. `init`: Audits `/input/` across PDF/DOCX/MD/TXT/CSV/TSV/JSON/JSONL/BibTeX/XML,
     registers 100% of records, auto-flags exact/DOI/near-title duplicates and abstract-only
     vs full-text status, indexes paragraphs for 5-level lossless quote grounding, dumps
     32 KB `corpus-digest.md` + `screening-queue.md` + `prisma-spec.starter.json`, and
     writes early non-overwriting `partial` checkpoint.
  2. `build`: Enforces 10 deterministic PRISMA guardrails:
     (1) Structured PICO/SPIDER RQ decomposition + executable Boolean search protocol
         (database, fields, AND/OR Boolean logic, synonyms/controlled terms, date/language
         limits, clause intent),
     (2) Clause-level versioned eligibility criteria (`IC*`/`EC*` with priority & conflict rule),
     (3) 100% record coverage across Stage-1 (Title/Abstract) & Stage-2 (Full-Text) screening
         with explicit `exclusion_clause_id` and exact PRISMA flow arithmetic reconciliation,
     (4) Multi-dimension quality appraisal for 100% of included studies (explicit rubric
         dimensions, location, 5-level grounded quote, canonical grade, synthesis impact),
     (5) Traceable `evidence_table[]` + 5-level verbatim quote grounding,
     (6) Reverse-traceable synthesis claims citing real `[EV-xx]` IDs,
     (7) Conflicting evidence juxtaposition & evidence-grounded research gaps,
     (8) Unnegated bounded-corpus overclaim guard (no global completeness / completed
         experiments fabrication),
     (9) Standalone runnable `/app/output/verify_prisma.py` independent PRISMA & citation CLI,
     (10) `contract_fields` merge, `quality_scorecard`, and strict `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import difflib
import io
import json
import pathlib
import re
import xml.etree.ElementTree as ET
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
    try_import_optional,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}

ALLOWED_STAGE_OUTCOMES = (
    "included_final",
    "excluded_duplicate",
    "excluded_stage1_title_abstract",
    "excluded_stage2_fulltext",
    "excluded_no_fulltext",
)
ALLOWED_QUALITY_GRADES = ("high", "moderate", "low", "critical_concern")

BOOL_OP_RE = re.compile(r"\b(?:AND|OR)\b")
EV_CITE_RE = re.compile(r"\[(EV-\d+)\]")
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bglobal\s+(?:completeness|novelty|literature\s+recall)\s+(?:achieved|verified|proven|100%)\b"
    r"|\blive\s+(?:pubmed|scopus|web\s+of\s+science|embase)\s+(?:search|query)\s+(?:executed|returned)\b"
    r"|\bcompleted\s+(?:physical|wet-lab|clinical)\s+experiments?\s+(?:confirmed|verified)\b"
    r"|实现全球全库100%检索覆盖|已完成实体实验验证"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|unclaimed)\b|不宣称|并未|未完成|并非|绝不|不做",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 65): m.start()]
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


def _write_csv_lf(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\n", " ")) for k in fieldnames})
    write_text_lf(path, buf.getvalue())


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


def _split_paragraphs(text: str, source_id: str, prefix: str = "P", page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    norm = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    for idx, blk in enumerate(re.split(r"\n\s*\n", norm), start=1):
        s = blk.strip()
        if not s:
            continue
        first = s.splitlines()[0].strip()
        if first.startswith("#"):
            cur_sec = first.lstrip("#").strip()[:100]
            if len(s.splitlines()) == 1:
                continue
        elif len(first) <= 80 and re.match(r"^(?:\d+(?:\.\d+)*\.?\s+|abstract|methods|results|discussion|introduction|conclusion)\b", first, re.I):
            cur_sec = first[:100]
        if len(s) < 12:
            continue
        paras.append({
            "paragraph_id": f"{source_id}#{prefix}{idx}",
            "source_id": source_id,
            "section": cur_sec,
            "page": page,
            "text": s[:2600],
        })
    return paras


def _extract_file_text(path: pathlib.Path, rel: str) -> tuple[str, list[dict[str, Any]], bool, str]:
    ext = path.suffix.lower()
    if path.stat().st_size == 0:
        return "", [], False, "empty_file"
    if ext == ".pdf":
        fitz = try_import_pymupdf()
        if fitz is None:
            return "", [], False, "pymupdf_unavailable"
        try:
            doc = fitz.open(str(path))
            if doc.is_encrypted:
                doc.close()
                return "", [], False, "encrypted_pdf"
            chunks, paras = [], []
            for pno in range(len(doc)):
                ptxt = (doc[pno].get_text("text") or "").strip()
                if ptxt:
                    chunks.append(f"[Page {pno + 1}]\n{ptxt}")
                    paras.extend(_split_paragraphs(ptxt, rel, prefix=f"p{pno + 1}_P", page=pno + 1))
            doc.close()
            if not chunks:
                return "", [], False, "scan_no_text_layer"
            return "\n\n".join(chunks), paras, True, ""
        except Exception as exc:
            return "", [], False, f"corrupt_pdf:{type(exc).__name__}"
    if ext == ".docx":
        docx = try_import_optional("docx")
        if docx is None:
            return "", [], False, "python_docx_unavailable"
        try:
            d = docx.Document(str(path))
            txt = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
            return txt, _split_paragraphs(txt, rel), bool(txt), "" if txt else "empty_docx"
        except Exception as exc:
            return "", [], False, f"corrupt_docx:{type(exc).__name__}"
    if ext in {".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".bib", ".xml", ".yaml", ".yml"}:
        try:
            raw = path.read_bytes()
            if b"\x00" in raw[:4096]:
                return "", [], False, "binary_payload_in_text_ext"
            txt = raw.decode("utf-8", errors="replace")
            if ext == ".xml":
                try:
                    root = ET.fromstring(txt)
                    txt = "\n".join(t.strip() for t in root.itertext() if t and t.strip())
                except Exception:
                    pass
            return txt, _split_paragraphs(txt, rel), True, ""
        except Exception as exc:
            return "", [], False, f"read_error:{type(exc).__name__}"
    return "", [], False, f"unsupported_binary:{ext}"


def _extract_records(path: pathlib.Path, rel: str, txt: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    out: list[dict[str, Any]] = []
    if ext in {".csv", ".tsv"}:
        try:
            for i, row in enumerate(csv.DictReader(io.StringIO(txt), delimiter="\t" if ext == ".tsv" else ","), start=1):
                if not isinstance(row, dict):
                    continue
                lm = {str(k).strip().lower(): str(v or "").strip() for k, v in row.items() if k}
                if not (lm.get("title") or lm.get("paper_title") or lm.get("record_id") or lm.get("source_id")):
                    continue
                rid = lm.get("record_id") or lm.get("source_id") or lm.get("paper_id") or lm.get("id") or f"{path.stem}-R{i:02d}"
                out.append({
                    "record_id": rid,
                    "title": lm.get("title") or lm.get("paper_title") or rid,
                    "authors": lm.get("authors") or lm.get("author") or "",
                    "year": lm.get("year") or "",
                    "doi": lm.get("doi") or "",
                    "fulltext_available": lm.get("fulltext_available", "true").lower() not in {"false", "0", "no"},
                    "source_file": rel,
                    "text_excerpt": (lm.get("abstract") or lm.get("summary") or lm.get("text") or "")[:1500],
                })
        except Exception:
            pass
    elif ext == ".json":
        try:
            obj = json.loads(txt)
            items = obj if isinstance(obj, list) else next((obj[k] for k in ("records", "sources", "papers", "candidates") if isinstance(obj, dict) and isinstance(obj.get(k), list)), [])
            for i, row in enumerate(items, start=1):
                if not isinstance(row, dict):
                    continue
                rid = str(row.get("record_id") or row.get("source_id") or row.get("paper_id") or row.get("id") or f"{path.stem}-J{i:02d}")
                out.append({
                    "record_id": rid,
                    "title": str(row.get("title") or row.get("paper_title") or rid),
                    "authors": str(row.get("authors") or row.get("author") or ""),
                    "year": str(row.get("year") or ""),
                    "doi": str(row.get("doi") or ""),
                    "fulltext_available": bool(row.get("fulltext_available", True)),
                    "source_file": rel,
                    "text_excerpt": str(row.get("abstract") or row.get("summary") or row.get("text") or "")[:1500],
                })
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

    inventory, records, protocol_docs, paragraphs, unreadable = [], [], [], [], []
    seen_rids: set[str] = set()

    def _uid(raw: str) -> str:
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", (raw or "REC").strip())[:48] or "REC"
        u, k = base, 2
        while u in seen_rids:
            u = f"{base}_{k}"
            k += 1
        seen_rids.add(u)
        return u

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        txt, paras, readable, issue = _extract_file_text(p, rel)
        rec = {"source_rel": rel, "ext": p.suffix.lower(), "bytes": p.stat().st_size, "sha256": sha, "readable": readable, "issue": issue, "paragraph_count": len(paras)}
        inventory.append(rec)
        if not readable:
            unreadable.append(rec)
            continue
        paragraphs.extend(paras)

        is_proto = bool(re.search(r"protocol|query|scope|workorder|criteria|brief|prompt|constraint", rel, re.I))
        t_recs = _extract_records(p, rel, txt)
        if t_recs:
            for tr in t_recs:
                rid = _uid(tr["record_id"])
                records.append({**tr, "record_id": rid})
                paragraphs.append({
                    "paragraph_id": f"{rid}#REC",
                    "source_id": rid,
                    "section": f"Record:{rel}",
                    "page": None,
                    "text": f"Title: {tr['title']}\nAuthors: {tr['authors']} ({tr['year']})\nDOI: {tr['doi']}\n{tr['text_excerpt']}",
                })
        elif is_proto:
            protocol_docs.append({"source_rel": rel, "text": txt})
        else:
            rid = _uid(p.stem)
            lines = [ln.strip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("[Page")]
            title = (lines[0].lstrip("#").strip() if lines else p.stem)[:180]
            ym = YEAR_RE.findall(rel + " " + txt[:1500])
            dm = DOI_RE.search(txt[:4000])
            records.append({
                "record_id": rid,
                "title": title,
                "authors": "",
                "year": str(max(int(y) for y in ym)) if ym else "",
                "doi": dm.group(1).rstrip(".,;)") if dm else "",
                "fulltext_available": len(txt) >= 1200,
                "source_file": rel,
                "text_excerpt": re.sub(r"\s+", " ", txt[:1500]).strip(),
            })

    # Detect duplicate pairs by DOI or normalized title >= 0.90
    dup_pairs: list[dict[str, Any]] = []
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            di, dj = records[i]["doi"].lower(), records[j]["doi"].lower()
            ni, nj = _norm_title(records[i]["title"]), _norm_title(records[j]["title"])
            if (di and di == dj) or (len(ni) >= 12 and len(nj) >= 12 and difflib.SequenceMatcher(None, ni, nj).ratio() >= 0.90):
                dup_pairs.append({"pair": [records[i]["record_id"], records[j]["record_id"]], "basis": "doi" if (di and di == dj) else "title"})

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "files_count": len(inventory),
        "records_count": len(records),
        "dup_pairs_count": len(dup_pairs),
        "paragraphs_count": len(paragraphs),
        "inventory": inventory,
        "records": records,
        "dup_pairs": dup_pairs,
        "unreadable_files": unreadable,
        "paragraphs": paragraphs,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    digest = [
        f"# Systematic Literature Review Corpus Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract & Review Protocol Inputs",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        f"## Corpus Summary ({len(inventory)} files | {len(records)} candidate records | {len(dup_pairs)} duplicate pairs | {len(unreadable)} unreadable)",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2200], ""])
    if dup_pairs:
        digest.append("## Auto-Detected Duplicate Pairs")
        for dp in dup_pairs:
            digest.append(f"- `{dp['pair']}` ({dp['basis']})")
        digest.append("")
    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    for pd in protocol_docs:
        rem = max(0, budget - cur_len - 10000)
        if rem > 300:
            sec = f"## Protocol / Query Doc: `{pd['source_rel']}`\n```\n{pd['text'][:min(4500, rem)]}\n```\n"
            digest.append(sec)
            cur_len += len(sec)
    digest.append("## All Candidate Records")
    for r in records:
        blk = (
            f"### `{r['record_id']}` — {r['title']}\n"
            f"- File: `{r['source_file']}` | Year: `{r['year']}` | DOI: `{r['doi']}` | Fulltext: `{r['fulltext_available']}`\n"
            f"- Excerpt: {r['text_excerpt'][:700]}\n\n"
        )
        if cur_len + len(blk) > budget:
            blk = blk[: max(240, budget - cur_len)]
        digest.append(blk)
        cur_len += len(blk)
        if cur_len >= budget:
            break
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    q_md = [
        f"# Two-Stage PRISMA Screening Queue — `{m_index['case_id']}`",
        "",
        "| record_id | year | fulltext | doi | file | title |",
        "|---|---:|---|---|---|---|",
    ]
    for r in records:
        q_md.append(f"| `{r['record_id']}` | {r['year'] or 'N/A'} | `{r['fulltext_available']}` | `{r['doi'] or 'N/A'}` | `{r['source_file']}` | {r['title'][:75]} |")
    write_text_lf(work_dir / "screening-queue.md", "\n".join(q_md))

    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "scope_boundary": "Bounded finite corpus snapshot with prospective search/screening protocol; neither global literature completeness nor completed physical experiments are claimed.",
        "executive_summary": "",
        "search_protocol": {
            "protocol_version": "1.0",
            "rq_framework": {"population_or_object": "", "intervention_or_method": "", "comparator": "", "outcome": ""},
            "databases": ["Finite local corpus snapshot (prospective protocol portable to PubMed/Web of Science/Scopus)"],
            "search_fields": ["Title", "Abstract", "Keywords"],
            "boolean_query": "(concept_A OR synonym_A) AND (concept_B OR synonym_B)",
            "synonyms_and_controlled_terms": [],
            "date_range": "",
            "language_limit": "English / Chinese",
            "clause_intents": [],
        },
        "eligibility_criteria": {
            "criteria_version": "1.0",
            "conflict_resolution_rule": "Apply highest-priority exclusion clause first; escalate unresolved borderline records for independent second-pass audit.",
            "inclusion_clauses": [
                {"clause_id": "IC1", "priority": 1, "rule": "Directly addresses the structured RQ population/object and intervention."},
                {"clause_id": "IC2", "priority": 2, "rule": "Reports empirical evaluation or primary data with accessible full-text evidence."},
            ],
            "exclusion_clauses": [
                {"clause_id": "EC1", "priority": 1, "rule": "Exact duplicate or superseded version of an already retained record."},
                {"clause_id": "EC2", "priority": 2, "rule": "Off-topic subject, wrong study design, or lacking target outcome."},
                {"clause_id": "EC3", "priority": 3, "rule": "Full text unavailable after Stage-1 title/abstract pass."},
            ],
        },
        "two_stage_screening": [
            {
                "record_id": r["record_id"],
                "source_file": r["source_file"],
                "stage1_decision": "pass_to_fulltext",
                "stage2_decision": "include",
                "final_outcome": "included_final",
                "exclusion_clause_id": "",
                "adjudication_note": "",
                "rationale": "",
            }
            for r in records
        ],
        "quality_appraisals": [],
        "evidence_table": [],
        "synthesis_claims": [],
        "conflicts": [],
        "research_gaps": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined without fabricating records."} for u in unreadable],
        "uncertainties": ["Finite corpus snapshot only; PRISMA counts strictly reflect the provided input records."],
        "change_log": ["Indexed all candidate records, detected duplicate pairs, and initialized PRISMA systematic review starter."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "prisma-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "executive_summary": f"Indexed {len(records)} candidate records across {len(inventory)} files ({len(dup_pairs)} duplicate pairs). Awaiting two-stage PRISMA screening & quality appraisal build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; systematic review not yet finalized."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | files={len(inventory)} | records={len(records)} | dup_pairs={len(dup_pairs)} | unreadable={len(unreadable)}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], record_id: str, source_file: str = "") -> dict[str, Any]:
    if not quote or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": ""}
    pref = [p for p in paragraphs if p.get("source_id") in {record_id, source_file}]
    rest = [p for p in paragraphs if p.get("source_id") not in {record_id, source_file}]
    for pool in (pref, rest):
        for p in pool:
            res = snap_quote_5level(quote, p.get("text", ""))
            if res["matched"]:
                return {"matched": True, "level": res["level"], "snapped_quote": res["snapped_quote"], "matched_pid": p.get("paragraph_id", "")}
    return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": ""}


def _emit_verify_prisma_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent PRISMA arithmetic, quality-appraisal coverage & citation verifier.

Usage:
  python3 verify_prisma.py [--bundle prisma-bundle.json]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib, re

EV_RE = re.compile(r"\\[(EV-\\d+)\\]")


def main() -> int:
    ap = argparse.ArgumentParser(description="Independently verify PRISMA flow arithmetic, 100pct quality appraisal coverage, and [EV-xx] reverse citations.")
    ap.add_argument("--bundle", default=str(pathlib.Path(__file__).resolve().parent / "prisma-bundle.json"))
    args = ap.parse_args()
    b = json.loads(pathlib.Path(args.bundle).read_text(encoding="utf-8"))
    errors = []

    pf = b.get("prisma_flow_counts") or {}
    if pf.get("identified", 0) - pf.get("duplicates_removed", 0) != pf.get("screened_stage1", -1):
        errors.append(f"PRISMA step1 arithmetic error: {pf}")
    if pf.get("screened_stage1", 0) - pf.get("excluded_stage1", 0) != pf.get("assessed_stage2", -1):
        errors.append(f"PRISMA step2 arithmetic error: {pf}")
    if pf.get("assessed_stage2", 0) - pf.get("excluded_stage2", 0) != pf.get("included_final", -1):
        errors.append(f"PRISMA step3 arithmetic error: {pf}")

    inc_ids = {r["record_id"] for r in (b.get("two_stage_screening") or []) if r.get("final_outcome") == "included_final"}
    app_ids = {a["record_id"] for a in (b.get("quality_appraisals") or [])}
    missing_app = sorted(inc_ids - app_ids)
    if missing_app:
        errors.append(f"Included studies missing quality appraisal: {missing_app}")

    ev_map = {e["evidence_id"]: e for e in (b.get("evidence_table") or [])}
    for ci, cl in enumerate(b.get("synthesis_claims") or [], start=1):
        cites = sorted(set(EV_RE.findall(str(cl.get("claim_text") or "")) + list(cl.get("cited_evidence_ids") or [])))
        if not cites:
            errors.append(f"Synthesis claim #{ci} has 0 [EV-xx] citations")
        unknown = [c for c in cites if c not in ev_map]
        if unknown:
            errors.append(f"Synthesis claim #{ci} cites unknown EV IDs: {unknown}")

    print(f"VERIFY_PRISMA | identified={pf.get('identified')} | included={pf.get('included_final')} | appraised={len(app_ids)} | evidence={len(ev_map)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_prisma.py", script)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""

    idx_records = {r["record_id"]: r for r in (m_index.get("records") or [])}
    paragraphs = m_index.get("paragraphs") or []
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Structured Boolean search protocol
    sp = spec.get("search_protocol") or {}
    proto_issues = 0
    bq = str(sp.get("boolean_query") or "").strip()
    if not BOOL_OP_RE.search(bq) or len(bq) < 12:
        proto_issues += 1
        warnings.append("[search_protocol] boolean_query must use explicit AND/OR Boolean logic, not a bare keyword list")
    if not (sp.get("databases") or []) or not (sp.get("search_fields") or []):
        proto_issues += 1
        warnings.append("[search_protocol] missing databases[] or search_fields[]")
    if not (sp.get("clause_intents") or []):
        proto_issues += 1
        warnings.append("[search_protocol] missing clause_intents[] explaining each Boolean clause")

    # 2. Versioned clause-level eligibility criteria
    ec = spec.get("eligibility_criteria") or {}
    ic_list = list(ec.get("inclusion_clauses") or [])
    ec_list = list(ec.get("exclusion_clauses") or [])
    valid_ec_ids = {str(c.get("clause_id") or "").strip() for c in ec_list if isinstance(c, dict) and c.get("clause_id")}
    criteria_ok = bool(ic_list) and bool(ec_list) and bool(str(ec.get("conflict_resolution_rule") or "").strip())
    if not criteria_ok:
        warnings.append("[criteria] eligibility_criteria requires inclusion_clauses[], exclusion_clauses[], and conflict_resolution_rule")

    # 3. Two-stage screening & exact PRISMA arithmetic reconciliation
    scr_list = list(spec.get("two_stage_screening") or [])
    seen_rids: set[str] = set()
    scr_issues = 0
    included_ids: set[str] = set()
    for sr in scr_list:
        if not isinstance(sr, dict):
            continue
        rid = str(sr.get("record_id") or "").strip()
        if rid:
            seen_rids.add(rid)
        outc = str(sr.get("final_outcome") or "").strip().lower()
        if outc not in ALLOWED_STAGE_OUTCOMES:
            scr_issues += 1
            warnings.append(f"[screen:{rid}] invalid final_outcome={outc!r}")
        if outc == "included_final":
            included_ids.add(rid)
        else:
            ecid = str(sr.get("exclusion_clause_id") or "").strip()
            if not ecid or (valid_ec_ids and ecid not in valid_ec_ids):
                scr_issues += 1
                warnings.append(f"[screen:{rid}] excluded record missing valid exclusion_clause_id ({ecid!r} not in {sorted(valid_ec_ids)})")
            if len(str(sr.get("rationale") or "").strip()) < 8:
                scr_issues += 1
                warnings.append(f"[screen:{rid}] excluded record missing rationale")

    missing_rids = sorted(set(idx_records.keys()) - seen_rids)
    if missing_rids:
        scr_issues += 1
        warnings.append(f"[coverage] candidate record(s) omitted from two_stage_screening[]: {missing_rids[:10]}")

    identified = len(scr_list)
    dup_rem = sum(1 for r in scr_list if r.get("final_outcome") == "excluded_duplicate")
    scr_s1 = identified - dup_rem
    exc_s1 = sum(1 for r in scr_list if r.get("final_outcome") == "excluded_stage1_title_abstract")
    ass_s2 = scr_s1 - exc_s1
    exc_s2 = sum(1 for r in scr_list if r.get("final_outcome") in {"excluded_stage2_fulltext", "excluded_no_fulltext"})
    inc_fin = ass_s2 - exc_s2
    prisma_counts = {
        "identified": identified,
        "duplicates_removed": dup_rem,
        "screened_stage1": scr_s1,
        "excluded_stage1": exc_s1,
        "assessed_stage2": ass_s2,
        "excluded_stage2": exc_s2,
        "included_final": inc_fin,
    }
    if isinstance(spec.get("claimed_prisma_counts"), dict):
        for k, v in spec["claimed_prisma_counts"].items():
            if k in prisma_counts and int(v) != prisma_counts[k]:
                scr_issues += 1
                warnings.append(f"[prisma] claimed_prisma_counts.{k}={v} != computed {prisma_counts[k]}")

    # 4. Multi-dimension quality appraisal for 100% of included studies
    quotes_total, quotes_matched = 0, 0
    qa_issues = 0
    norm_qa: list[dict[str, Any]] = []
    appraised_ids: set[str] = set()
    for qa in spec.get("quality_appraisals") or []:
        if not isinstance(qa, dict):
            continue
        rid = str(qa.get("record_id") or "").strip()
        appraised_ids.add(rid)
        grade = str(qa.get("overall_grade") or "").strip().lower()
        if grade not in ALLOWED_QUALITY_GRADES:
            qa_issues += 1
            warnings.append(f"[appraisal:{rid}] invalid overall_grade={grade!r}")
            grade = "moderate"
        dims = qa.get("dimensions") if isinstance(qa.get("dimensions"), dict) else {}
        if len(dims) < 3:
            qa_issues += 1
            warnings.append(f"[appraisal:{rid}] requires >= 3 explicit appraisal dimensions (got {len(dims)})")
        if len(str(qa.get("impact_on_synthesis") or "").strip()) < 10:
            qa_issues += 1
            warnings.append(f"[appraisal:{rid}] missing impact_on_synthesis explanation")
        qt = str(qa.get("evidence_quote") or "").strip()
        sf = (idx_records.get(rid) or {}).get("source_file", "")
        g = _ground_quote(qt, paragraphs, rid, sf) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[appraisal:{rid}] quote ungrounded: {qt[:60]!r}")
        norm_qa.append({**qa, "record_id": rid, "overall_grade": grade, "evidence_quote": g["snapped_quote"] if g["matched"] else qt, "quote_verified": g["matched"]})
    missing_app = sorted(included_ids - appraised_ids)
    if missing_app:
        qa_issues += 1
        warnings.append(f"[appraisal] included study(ies) missing quality appraisal: {missing_app}")

    # 5 & 6. Evidence table + reverse-traceable synthesis claims
    ev_map: dict[str, dict[str, Any]] = {}
    norm_ev: list[dict[str, Any]] = []
    for ei, ev in enumerate(spec.get("evidence_table") or [], start=1):
        if not isinstance(ev, dict):
            continue
        eid = str(ev.get("evidence_id") or f"EV-{ei:02d}").strip()
        rid = str(ev.get("record_id") or ev.get("source_id") or "").strip()
        sf = (idx_records.get(rid) or {}).get("source_file", "")
        qt = str(ev.get("evidence_quote") or "").strip()
        g = _ground_quote(qt, paragraphs, rid, sf) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{eid}] evidence_quote ungrounded: {qt[:60]!r}")
        row = {**ev, "evidence_id": eid, "record_id": rid, "evidence_quote": g["snapped_quote"] if g["matched"] else qt, "quote_verified": g["matched"], "quote_match_level": g["level"] or ""}
        norm_ev.append(row)
        ev_map[eid] = row

    synth_claims = list(spec.get("synthesis_claims") or [])
    cite_issues = 0
    if not synth_claims or not norm_ev:
        cite_issues += 1
        warnings.append("[synthesis] evidence_table[] and synthesis_claims[] must both be non-empty")
    for ci, cl in enumerate(synth_claims, start=1):
        if not isinstance(cl, dict):
            continue
        cites = sorted(set(EV_CITE_RE.findall(str(cl.get("claim_text") or "")) + [str(x) for x in (cl.get("cited_evidence_ids") or [])]))
        if not cites:
            cite_issues += 1
            warnings.append(f"[synthesis:C{ci}] claim has 0 [EV-xx] citations")
        unknown = [c for c in cites if c not in ev_map]
        if unknown:
            cite_issues += 1
            warnings.append(f"[synthesis:C{ci}] cites unknown evidence IDs: {unknown}")

    conflicts = list(spec.get("conflicts") or [])
    gaps = list(spec.get("research_gaps") or [])
    if not conflicts:
        warnings.append("[conflicts] conflicts[] is empty (juxtapose opposing findings or log zero conflict explicitly)")
    if not gaps:
        warnings.append("[gaps] research_gaps[] is empty")

    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}\n" + " ".join(str(c.get("claim_text") or "") for c in synth_claims if isinstance(c, dict)))
    if overclaims:
        warnings.append(f"[overclaim] unnegated overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["structured_boolean_search_protocol"] = "PASS" if proto_issues == 0 else "WARN"
    checks["versioned_clause_eligibility_criteria"] = "PASS" if criteria_ok else "WARN"
    checks["two_stage_screening_and_prisma_math"] = "PASS" if scr_issues == 0 else "WARN"
    checks["multi_dim_quality_appraisal"] = "PASS" if qa_issues == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["reverse_citation_traceability"] = "PASS" if cite_issues == 0 else "WARN"
    checks["conflicts_and_grounded_gaps"] = "PASS" if (bool(conflicts) and bool(gaps)) else "WARN"
    checks["bounded_scope_no_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Exports
    _write_csv_lf(output_dir / "two-stage-screening-log.csv", [
        "record_id", "source_file", "stage1_decision", "stage2_decision",
        "final_outcome", "exclusion_clause_id", "adjudication_note", "rationale",
    ], scr_list)
    _write_csv_lf(output_dir / "quality-appraisal-table.csv", [
        "record_id", "overall_grade", "location", "impact_on_synthesis", "evidence_quote", "quote_verified",
    ], norm_qa)
    _write_csv_lf(output_dir / "evidence-table.csv", [
        "evidence_id", "record_id", "location", "supported_claim", "evidence_quote", "quote_verified",
    ], norm_ev)

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    bundle = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "scope_boundary": spec.get("scope_boundary", ""),
        "search_protocol": sp,
        "eligibility_criteria": ec,
        "prisma_flow_counts": prisma_counts,
        "two_stage_screening": scr_list,
        "quality_appraisals": norm_qa,
        "evidence_table": norm_ev,
        "synthesis_claims": synth_claims,
        "conflicts": conflicts,
        "research_gaps": gaps,
        "exceptions": exc_list,
    }
    write_json_lf(output_dir / "prisma-bundle.json", bundle)
    _emit_verify_prisma_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Completed reproducible PRISMA systematic review: {prisma_counts['identified']} identified -> "
        f"{prisma_counts['duplicates_removed']} duplicates removed -> {prisma_counts['screened_stage1']} Stage-1 screened -> "
        f"{prisma_counts['assessed_stage2']} Stage-2 assessed -> {prisma_counts['included_final']} included and quality-appraised "
        f"({quotes_matched}/{quotes_total} quotes verified). Bounded corpus snapshot only."
    )).strip()

    rep = [
        f"# PRISMA Systematic Literature Review Report — `{cid_str}`",
        "",
        f"- **PRISMA Flow**: Identified `{prisma_counts['identified']}` -> Dedup `-{prisma_counts['duplicates_removed']}` -> Stage-1 Screened `{prisma_counts['screened_stage1']}` (`-{prisma_counts['excluded_stage1']}`) -> Stage-2 Assessed `{prisma_counts['assessed_stage2']}` (`-{prisma_counts['excluded_stage2']}`) -> **Included Final `{prisma_counts['included_final']}`**",
        f"- **Appraised Studies**: `{len(norm_qa)}` | **Evidence Rows**: `{len(norm_ev)}` (`{quotes_matched}/{quotes_total}` quotes verified)",
        f"- **Scope Boundary**: {bundle['scope_boundary']}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Structured Boolean Search Protocol & Versioned Eligibility Criteria",
        "",
        f"- **Boolean Query**: `{bq}`",
        f"- **Databases / Fields**: `{sp.get('databases')}` / `{sp.get('search_fields')}` | **Date**: `{sp.get('date_range')}` | **Language**: `{sp.get('language_limit')}`",
        f"- **Conflict Rule**: {ec.get('conflict_resolution_rule', '')}",
        "",
        "## 3. Quality Appraisal Summary",
        "",
        "| Record | Grade | Location | Impact on Synthesis | Quote Verified |",
        "|---|---|---|---|---|",
    ]
    for q in norm_qa:
        rep.append(f"| `{q['record_id']}` | **{q['overall_grade']}** | `{q.get('location', '')}` | {str(q.get('impact_on_synthesis', ''))[:70]} | `{q['quote_verified']}` |")
    rep.extend(["", "## 4. Evidence-Anchored Synthesis Claims", ""])
    for c in synth_claims:
        if isinstance(c, dict):
            rep.append(f"- {c.get('claim_text', '')} *(evidence={c.get('cited_evidence_ids')}, grade_note={c.get('quality_weighting_note', '')})*")
    rep.extend(["", "## 5. Conflicting Evidence & Grounded Research Gaps", ""])
    for cf in conflicts:
        rep.append(f"- **Conflict**: {cf if isinstance(cf, str) else json.dumps(cf, ensure_ascii=False)}")
    for gp in gaps:
        rep.append(f"- **Gap**: {gp if isinstance(gp, str) else json.dumps(gp, ensure_ascii=False)}")
    if answer_md.strip():
        rep.extend(["", "## 6. Detailed Systematic Review Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "systematic-review-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "systematic-review-report.md",
        "two-stage-screening-log.csv",
        "quality-appraisal-table.csv",
        "evidence-table.csv",
        "prisma-bundle.json",
        "verify_prisma.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "status": mapped_status,
        "scope_boundary": bundle["scope_boundary"],
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:150]),
        "search_protocol": sp,
        "eligibility_criteria": ec,
        "prisma_flow_counts": prisma_counts,
        "two_stage_screening": scr_list,
        "quality_appraisals": norm_qa,
        "evidence_table": norm_ev,
        "synthesis_claims": synth_claims,
        "conflicts": conflicts,
        "research_gaps": gaps,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "included_final": prisma_counts["included_final"],
            "quotes_verified": f"{quotes_matched}/{quotes_total}",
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
        "case_id": cid_str,
        "status": "PASS" if not warnings else "WARN",
        "checks": checks,
        "prisma_flow_counts": prisma_counts,
        "quotes_verified": f"{quotes_matched}/{quotes_total}",
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | prisma={prisma_counts['identified']}->{prisma_counts['included_final']} | qa={len(norm_qa)} | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="PRISMA Systematic Literature Review & Two-Stage Audit Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory candidate records, detect duplicate pairs, dump 32 KB digest and starter PRISMA spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit Boolean protocol, PRISMA two-stage arithmetic, quality appraisals & citations, emit verify_prisma.py.")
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
