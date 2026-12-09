#!/usr/bin/env python3
"""Evidence-Anchored Scientific Literature Review Synthesis & Reverse-Audit Engine (v1.0.0).

Pure Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) executing the linked
4-stage literature review workflow on finite multi-source corpora:
  1. `init`: Audits `/input/` across PDF/DOCX/MD/TXT/CSV/TSV/JSON/JSONL/BibTeX/XML,
     registers 100% of real sources/records, flags abstract-only vs full-text & potential
     duplicates, indexes paragraphs for 5-level lossless quote grounding, dumps 32 KB
     `corpus-digest.md` + exact `case.json` contract, `source-inventory.md`,
     `review-spec.starter.json`, and early non-overwriting `partial` checkpoint.
  2. `build`: Enforces 10 deterministic guardrails:
     (1) Explicit pre-writing screening protocol + 100% source screening log (handling
         duplicates & abstract-only records honestly),
     (2) Data-driven theme taxonomy (rejecting generic boilerplate theme names and
         requiring per-theme source backing + boundaries),
     (3) Structured `evidence_table[]` with canonical `evidence_strength`
         (`established` / `suggestive` / `contested` / `limited_abstract_only`) and
         5-level lossless quote grounding,
     (4) Reverse-traceable `draft_sections[]` where every cited `[EV-xx]` resolves to a
         real `evidence_table` row and every `evidence_id` used is traceable,
     (5) Strength calibration guard (forbids absolute certainty phrasing when backed only
         by `suggestive` / `contested` / `limited_abstract_only` evidence!),
     (6) Side-by-side conflicting evidence + evidence-grounded research gaps,
     (7) Unnegated bounded-corpus overclaim guard (no global completeness / completed
         experiments fabrication),
     (8) Standalone `verify_review.py` reverse-citation & calibration verifier CLI,
     (9) Full `literature-review-draft.md` + `evidence-table.csv` + `screening-log.csv`,
     (10) `contract_fields` merge, `quality_scorecard`, and strict `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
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

ALLOWED_SCREEN_STATUS = ("included", "abstract_only_included", "excluded", "duplicate_excluded")
ALLOWED_STRENGTH = ("established", "suggestive", "contested", "limited_abstract_only")
STRENGTH_ALIASES = {
    "established": "established",
    "proven": "established",
    "strong": "established",
    "已被证明": "established",
    "suggestive": "suggestive",
    "indicative": "suggestive",
    "moderate": "suggestive",
    "有提示性证据": "suggestive",
    "contested": "contested",
    "conflicting": "contested",
    "disputed": "contested",
    "仍有争议": "contested",
    "limited_abstract_only": "limited_abstract_only",
    "abstract_only": "limited_abstract_only",
    "limited": "limited_abstract_only",
    "仅摘要有限证据": "limited_abstract_only",
}
ALLOWED_POLARITY = ("supporting", "contradicting", "conditional")

GENERIC_THEME_NAMES = {
    "background", "introduction", "methods", "methodology", "results", "discussion",
    "challenges", "future work", "outlook", "conclusion", "summary", "overview",
    "背景", "方法", "挑战", "展望", "总结", "结论", "概述",
}

ABSOLUTE_CERTAINTY_RE = re.compile(
    r"(?:\b(?:conclusively\s+proven|definitively\s+established|universally\s+confirmed|beyond\s+doubt|proves\s+beyond\s+doubt)\b|"
    r"已被完全证明|毫无疑问地证实|已彻底定论|完全确立无争议)",
    re.I,
)
OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bglobal\s+(?:completeness|coverage|novelty)\s+(?:achieved|verified|proven|100%)\b"
    r"|\bexhaustive\s+(?:global|all-time)\s+literature\s+coverage\b"
    r"|\bcompleted\s+(?:physical|wet-lab|clinical)\s+experiments?\s+(?:confirmed|verified)\b"
    r"|覆盖全球全部相关文献|已完成实体实验验证"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|unclaimed)\b|不宣称|并未|未完成|并非|绝不|不做",
    re.I,
)
EV_CITE_RE = re.compile(r"\[(EV-\d+)\]")
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")


def _has_unnegated_match(pattern: re.Pattern[str], text: str) -> list[str]:
    hits: list[str] = []
    for m in pattern.finditer(text or ""):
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


def _extract_table_records(path: pathlib.Path, rel: str, txt: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    out: list[dict[str, Any]] = []
    if ext in {".csv", ".tsv"}:
        try:
            for i, row in enumerate(csv.DictReader(io.StringIO(txt), delimiter="\t" if ext == ".tsv" else ","), start=1):
                if not isinstance(row, dict):
                    continue
                lm = {str(k).strip().lower(): str(v or "").strip() for k, v in row.items() if k}
                if not (lm.get("title") or lm.get("paper_title") or lm.get("source_id") or lm.get("record_id")):
                    continue
                sid = lm.get("record_id") or lm.get("source_id") or lm.get("paper_id") or lm.get("id") or f"{path.stem}-R{i:02d}"
                abs_txt = lm.get("abstract") or lm.get("summary") or lm.get("text") or ""
                ft_flag = lm.get("fulltext_available", "").lower() in {"true", "1", "yes"}
                out.append({
                    "source_id": sid,
                    "title": lm.get("title") or lm.get("paper_title") or sid,
                    "authors": lm.get("authors") or lm.get("author") or "",
                    "year": lm.get("year") or "",
                    "doi": lm.get("doi") or "",
                    "source_file": rel,
                    "fulltext_available": ft_flag,
                    "text_excerpt": abs_txt[:1500],
                })
        except Exception:
            pass
    elif ext == ".json":
        try:
            obj = json.loads(txt)
            items = obj if isinstance(obj, list) else next((obj[k] for k in ("records", "sources", "papers", "literature") if isinstance(obj, dict) and isinstance(obj.get(k), list)), [])
            for i, row in enumerate(items, start=1):
                if not isinstance(row, dict):
                    continue
                sid = str(row.get("record_id") or row.get("source_id") or row.get("paper_id") or row.get("id") or f"{path.stem}-J{i:02d}")
                out.append({
                    "source_id": sid,
                    "title": str(row.get("title") or row.get("paper_title") or sid),
                    "authors": str(row.get("authors") or row.get("author") or ""),
                    "year": str(row.get("year") or ""),
                    "doi": str(row.get("doi") or ""),
                    "source_file": rel,
                    "fulltext_available": bool(row.get("fulltext_available", False)),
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

    inventory, sources, protocol_docs, paragraphs, unreadable = [], [], [], [], []
    seen_sids: set[str] = set()

    def _uid(raw_id: str) -> str:
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", (raw_id or "SRC").strip())[:48] or "SRC"
        u, k = base, 2
        while u in seen_sids:
            u = f"{base}_{k}"
            k += 1
        seen_sids.add(u)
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
        t_recs = _extract_table_records(p, rel, txt)
        if t_recs:
            for tr in t_recs:
                sid = _uid(tr["source_id"])
                sources.append({**tr, "source_id": sid})
                paragraphs.append({
                    "paragraph_id": f"{sid}#REC",
                    "source_id": sid,
                    "section": f"Record:{rel}",
                    "page": None,
                    "text": f"Title: {tr['title']}\nAuthors: {tr['authors']} ({tr['year']})\nDOI: {tr['doi']}\n{tr['text_excerpt']}",
                })
        elif is_proto:
            protocol_docs.append({"source_rel": rel, "text": txt})
        else:
            sid = _uid(p.stem)
            lines = [ln.strip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("[Page")]
            title = (lines[0].lstrip("#").strip() if lines else p.stem)[:180]
            ym = YEAR_RE.findall(rel + " " + txt[:1500])
            dm = DOI_RE.search(txt[:4000])
            sources.append({
                "source_id": sid,
                "title": title,
                "authors": "",
                "year": str(max(int(y) for y in ym)) if ym else "",
                "doi": dm.group(1).rstrip(".,;)") if dm else "",
                "source_file": rel,
                "fulltext_available": len(txt) >= 1500,
                "text_excerpt": re.sub(r"\s+", " ", txt[:1600]).strip(),
            })

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "files_count": len(inventory),
        "sources_count": len(sources),
        "paragraphs_count": len(paragraphs),
        "inventory": inventory,
        "sources": sources,
        "unreadable_files": unreadable,
        "paragraphs": paragraphs,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # 32 KB corpus-digest.md
    digest = [
        f"# Literature Review Synthesis Corpus Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract & Review Question",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        f"## Corpus Summary ({len(inventory)} files | {len(sources)} sources | {len(protocol_docs)} protocol docs | {len(unreadable)} unreadable)",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2200], ""])
    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    for pd in protocol_docs:
        rem = max(0, budget - cur_len - 10000)
        if rem > 300:
            sec = f"## Protocol / Query Doc: `{pd['source_rel']}`\n```\n{pd['text'][:min(4500, rem)]}\n```\n"
            digest.append(sec)
            cur_len += len(sec)
    digest.append("## All Literature Sources")
    for s in sources:
        blk = (
            f"### `{s['source_id']}` — {s['title']}\n"
            f"- File: `{s['source_file']}` | Year: `{s['year']}` | DOI: `{s['doi']}` | Fulltext: `{s['fulltext_available']}`\n"
            f"- Excerpt: {s['text_excerpt'][:750]}\n\n"
        )
        if cur_len + len(blk) > budget:
            blk = blk[: max(240, budget - cur_len)]
        digest.append(blk)
        cur_len += len(blk)
        if cur_len >= budget:
            break
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    inv_md = [
        f"# Source Inventory — `{m_index['case_id']}`",
        "",
        "| source_id | year | fulltext | doi | file | title |",
        "|---|---:|---|---|---|---|",
    ]
    for s in sources:
        inv_md.append(f"| `{s['source_id']}` | {s['year'] or 'N/A'} | `{s['fulltext_available']}` | `{s['doi'] or 'N/A'}` | `{s['source_file']}` | {s['title'][:75]} |")
    write_text_lf(work_dir / "source-inventory.md", "\n".join(inv_md))

    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "scope_boundary": "Bounded finite corpus only; neither global literature completeness nor completed experiments are claimed.",
        "executive_summary": "",
        "screening_protocol": {
            "research_question": str(case_obj.get("research_question") or case_obj.get("question") or case_obj.get("topic") or ""),
            "inclusion_criteria": ["IC1: Directly addresses the review research question with empirical or methodological evidence."],
            "exclusion_criteria": ["EC1: Off-topic or duplicate superseded record."],
            "abstract_only_policy": "Records with abstract-only access are explicitly tagged abstract_only_included and capped at limited_abstract_only evidence strength.",
        },
        "screening_records": [
            {
                "source_id": s["source_id"],
                "source_file": s["source_file"],
                "fulltext_available": s["fulltext_available"],
                "screen_status": "included" if s["fulltext_available"] else "abstract_only_included",
                "reason": "",
            }
            for s in sources
        ],
        "themes": [
            {
                "theme_id": "TH-01",
                "theme_name": "Specific Domain Mechanism Theme (replace with corpus-derived name)",
                "supporting_source_ids": [sources[0]["source_id"]] if sources else [],
                "boundary_note": "",
                "conflict_or_tension": "",
            }
        ],
        "evidence_table": [
            {
                "evidence_id": "EV-01",
                "source_id": sources[0]["source_id"] if sources else "",
                "theme_id": "TH-01",
                "location": "",
                "evidence_quote": "",
                "supported_claim": "",
                "evidence_strength": "suggestive",
                "polarity": "supporting",
            }
        ],
        "draft_sections": [
            {
                "theme_id": "TH-01",
                "heading": "Specific Domain Theme Heading",
                "paragraphs": [
                    {
                        "paragraph_text": "Write calibrated synthesis citing [EV-01].",
                        "cited_evidence_ids": ["EV-01"],
                    }
                ],
            }
        ],
        "conflicts": [],
        "research_gaps": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Finite corpus snapshot only; abstract-only records are capped at limited_abstract_only strength."],
        "change_log": ["Indexed all corpus sources and initialized 4-stage linked literature review starter."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "review-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "executive_summary": f"Indexed {len(sources)} sources across {len(inventory)} files. Awaiting 4-stage evidence-anchored literature review build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; literature review synthesis not yet finalized."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | files={len(inventory)} | sources={len(sources)} | unreadable={len(unreadable)}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], source_id: str, source_file: str = "") -> dict[str, Any]:
    if not quote or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": ""}
    pref = [p for p in paragraphs if p.get("source_id") in {source_id, source_file}]
    rest = [p for p in paragraphs if p.get("source_id") not in {source_id, source_file}]
    for pool in (pref, rest):
        for p in pool:
            res = snap_quote_5level(quote, p.get("text", ""))
            if res["matched"]:
                return {"matched": True, "level": res["level"], "snapped_quote": res["snapped_quote"], "matched_pid": p.get("paragraph_id", "")}
    return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": ""}


def _emit_verify_review_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent reverse-citation & strength-calibration verifier for literature review outputs.

Usage:
  python3 verify_review.py [--bundle review-bundle.json]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib, re

EV_RE = re.compile(r"\\[(EV-\\d+)\\]")
ABS_RE = re.compile(r"(?:conclusively\\s+proven|definitively\\s+established|universally\\s+confirmed|已被完全证明|毫无疑问地证实)", re.I)


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify every [EV-xx] citation resolves to verified verbatim evidence and passes strength calibration.")
    ap.add_argument("--bundle", default=str(pathlib.Path(__file__).resolve().parent / "review-bundle.json"))
    args = ap.parse_args()
    b = json.loads(pathlib.Path(args.bundle).read_text(encoding="utf-8"))
    ev_map = {e["evidence_id"]: e for e in (b.get("evidence_table") or [])}
    errors = []

    cited_total = 0
    for sec in b.get("draft_sections") or []:
        for pi, para in enumerate(sec.get("paragraphs") or [], start=1):
            txt = str(para.get("paragraph_text") or "")
            cites = sorted(set(EV_RE.findall(txt) + list(para.get("cited_evidence_ids") or [])))
            if not cites:
                errors.append(f"Section {sec.get('theme_id')} para #{pi} has 0 [EV-xx] citations")
            cited_total += len(cites)
            missing = [c for c in cites if c not in ev_map]
            if missing:
                errors.append(f"Section {sec.get('theme_id')} para #{pi} cites unknown evidence IDs: {missing}")
            valid_evs = [ev_map[c] for c in cites if c in ev_map]
            if valid_evs and all(e.get("evidence_strength") != "established" for e in valid_evs) and ABS_RE.search(txt):
                errors.append(f"Section {sec.get('theme_id')} para #{pi} over-escalates non-established evidence with absolute certainty wording")

    unverified = [e["evidence_id"] for e in ev_map.values() if e.get("evidence_quote") and not e.get("quote_verified")]
    if unverified:
        errors.append(f"Unverified quotes in evidence_table: {unverified}")

    print(f"VERIFY_REVIEW | evidence_rows={len(ev_map)} | citations_checked={cited_total} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_review.py", script)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""

    idx_sources = {s["source_id"]: s for s in (m_index.get("sources") or [])}
    paragraphs = m_index.get("paragraphs") or []
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Pre-writing screening protocol + 100% source screening
    proto = spec.get("screening_protocol") or {}
    proto_ok = bool(proto.get("inclusion_criteria")) and bool(proto.get("exclusion_criteria"))
    if not proto_ok:
        warnings.append("[protocol] screening_protocol requires explicit inclusion_criteria[] and exclusion_criteria[]")

    screen_recs = list(spec.get("screening_records") or [])
    seen_sids: set[str] = set()
    abstract_only_ids: set[str] = set()
    bad_screen = 0
    for sr in screen_recs:
        if not isinstance(sr, dict):
            continue
        sid = str(sr.get("source_id") or "").strip()
        if sid:
            seen_sids.add(sid)
        st = str(sr.get("screen_status") or "").strip().lower()
        if st not in ALLOWED_SCREEN_STATUS:
            bad_screen += 1
            warnings.append(f"[screen:{sid}] invalid screen_status={st!r}")
        if st == "abstract_only_included" or not sr.get("fulltext_available", True):
            abstract_only_ids.add(sid)
    missing_sources = sorted(set(idx_sources.keys()) - seen_sids)
    if missing_sources:
        warnings.append(f"[coverage] source(s) omitted from screening_records[]: {missing_sources[:10]}")

    # 2. Data-driven themes (reject bare generic boilerplate headings)
    themes = list(spec.get("themes") or [])
    theme_issues = 0
    theme_ids: set[str] = set()
    if not themes:
        theme_issues += 1
        warnings.append("[themes] themes[] is empty")
    for th in themes:
        if not isinstance(th, dict):
            continue
        tid = str(th.get("theme_id") or "").strip()
        tname = str(th.get("theme_name") or "").strip()
        theme_ids.add(tid)
        if tname.lower() in GENERIC_THEME_NAMES or len(tname) < 5:
            theme_issues += 1
            warnings.append(f"[theme:{tid}] theme_name={tname!r} is generic boilerplate; derive domain-specific themes from corpus")
        if not (th.get("supporting_source_ids") or []):
            theme_issues += 1
            warnings.append(f"[theme:{tid}] missing supporting_source_ids[]")

    # 3. Evidence table + 5-level quote grounding + abstract-only strength cap
    quotes_total, quotes_matched = 0, 0
    ev_issues = 0
    norm_ev: list[dict[str, Any]] = []
    ev_map: dict[str, dict[str, Any]] = {}
    for idx_e, ev in enumerate(spec.get("evidence_table") or [], start=1):
        if not isinstance(ev, dict):
            continue
        eid = str(ev.get("evidence_id") or f"EV-{idx_e:02d}").strip()
        sid = str(ev.get("source_id") or "").strip()
        sf = (idx_sources.get(sid) or {}).get("source_file", "")
        strength = STRENGTH_ALIASES.get(str(ev.get("evidence_strength") or "").strip().lower())
        if strength not in ALLOWED_STRENGTH:
            ev_issues += 1
            warnings.append(f"[{eid}] invalid evidence_strength={ev.get('evidence_strength')!r}")
            strength = "suggestive"
        if sid in abstract_only_ids and strength == "established":
            ev_issues += 1
            warnings.append(f"[{eid}] source {sid} is abstract-only; cannot claim evidence_strength='established'")
        pol = str(ev.get("polarity") or "supporting").strip().lower()
        if pol not in ALLOWED_POLARITY:
            ev_issues += 1
            warnings.append(f"[{eid}] invalid polarity={pol!r}")
            pol = "supporting"
        qt = str(ev.get("evidence_quote") or "").strip()
        g = _ground_quote(qt, paragraphs, sid, sf) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{eid}] evidence_quote ungrounded: {qt[:60]!r}")
        row = {
            **ev,
            "evidence_id": eid,
            "source_id": sid,
            "evidence_strength": strength,
            "polarity": pol,
            "evidence_quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
            "quote_match_level": g["level"] or "",
            "matched_paragraph_id": g["matched_pid"],
        }
        norm_ev.append(row)
        ev_map[eid] = row
    if not norm_ev:
        ev_issues += 1
        warnings.append("[evidence] evidence_table[] is empty")

    # 4 & 5. Reverse-traceable draft sections + strength calibration
    draft_sections = list(spec.get("draft_sections") or [])
    citation_issues = 0
    calibration_issues = 0
    if not draft_sections:
        citation_issues += 1
        warnings.append("[draft] draft_sections[] is empty")
    for sec in draft_sections:
        if not isinstance(sec, dict):
            continue
        paras = list(sec.get("paragraphs") or [])
        if not paras:
            citation_issues += 1
            warnings.append(f"[draft:{sec.get('theme_id')}] has 0 paragraphs")
        for pi, p in enumerate(paras, start=1):
            if not isinstance(p, dict):
                continue
            ptxt = str(p.get("paragraph_text") or "").strip()
            inline_cites = EV_CITE_RE.findall(ptxt)
            decl_cites = [str(x).strip() for x in (p.get("cited_evidence_ids") or []) if str(x).strip()]
            all_cites = sorted(set(inline_cites + decl_cites))
            if not all_cites:
                citation_issues += 1
                warnings.append(f"[draft:{sec.get('theme_id')}#P{pi}] paragraph has 0 [EV-xx] citations")
            unknown = [c for c in all_cites if c not in ev_map]
            if unknown:
                citation_issues += 1
                warnings.append(f"[draft:{sec.get('theme_id')}#P{pi}] unknown evidence IDs cited: {unknown}")
            valid_evs = [ev_map[c] for c in all_cites if c in ev_map]
            if valid_evs and all(e["evidence_strength"] != "established" for e in valid_evs):
                abs_hits = _has_unnegated_match(ABSOLUTE_CERTAINTY_RE, ptxt)
                if abs_hits:
                    calibration_issues += 1
                    warnings.append(f"[calibration:{sec.get('theme_id')}#P{pi}] absolute certainty wording {abs_hits} unsupported by non-established evidence {all_cites}")

    # 6. Conflicts & evidence-grounded research gaps
    conflicts = list(spec.get("conflicts") or [])
    gaps = list(spec.get("research_gaps") or [])
    if not conflicts:
        warnings.append("[conflicts] conflicts[] is empty (juxtapose opposing studies or explicitly log zero conflict observed)")
    if not gaps:
        warnings.append("[gaps] research_gaps[] is empty")

    # 7. Bounded-corpus overclaim guard
    blob = "\n".join([
        str(spec.get("executive_summary") or ""),
        answer_md,
        " ".join(str(p.get("paragraph_text") or "") for s in draft_sections if isinstance(s, dict) for p in (s.get("paragraphs") or []) if isinstance(p, dict)),
    ])
    overclaims = _has_unnegated_match(OVERCLAIM_RE, blob)
    if overclaims:
        warnings.append(f"[overclaim] unnegated global-completeness/experiment overclaim(s): {overclaims[:5]}")

    # 8. Unreadable quarantine
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["screening_protocol_and_100pct"] = "PASS" if (proto_ok and not missing_sources and bad_screen == 0) else "WARN"
    checks["data_driven_themes"] = "PASS" if theme_issues == 0 else "WARN"
    checks["evidence_table_and_abstract_cap"] = "PASS" if ev_issues == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["reverse_citation_traceability"] = "PASS" if citation_issues == 0 else "WARN"
    checks["evidence_strength_calibration"] = "PASS" if calibration_issues == 0 else "WARN"
    checks["conflicts_and_grounded_gaps"] = "PASS" if (bool(conflicts) and bool(gaps)) else "WARN"
    checks["bounded_scope_no_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Write CSVs, JSON bundle, draft Markdown, and verify_review.py
    _write_csv_lf(output_dir / "screening-log.csv", [
        "source_id", "source_file", "fulltext_available", "screen_status", "reason",
    ], screen_recs)
    _write_csv_lf(output_dir / "evidence-table.csv", [
        "evidence_id", "source_id", "theme_id", "location", "evidence_strength",
        "polarity", "supported_claim", "evidence_quote", "quote_verified",
    ], norm_ev)

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    bundle = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "scope_boundary": spec.get("scope_boundary", ""),
        "screening_protocol": proto,
        "screening_records": screen_recs,
        "themes": themes,
        "evidence_table": norm_ev,
        "draft_sections": draft_sections,
        "conflicts": conflicts,
        "research_gaps": gaps,
        "exceptions": exc_list,
    }
    write_json_lf(output_dir / "review-bundle.json", bundle)
    _emit_verify_review_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Synthesized {len(screen_recs)} screened sources into {len(themes)} corpus-derived themes, "
        f"{len(norm_ev)} verbatim-grounded evidence rows ({quotes_matched}/{quotes_total} verified), "
        f"{len(conflicts)} conflict syntheses, and {len(gaps)} evidence-grounded research gaps. Bounded finite corpus only."
    )).strip()

    draft_md = [
        f"# Evidence-Anchored Literature Review Draft — `{cid_str}`",
        "",
        f"- **Screened Sources**: `{len(screen_recs)}` | **Themes**: `{len(themes)}` | **Evidence Rows**: `{len(norm_ev)}` (`{quotes_matched}/{quotes_total}` quotes verified) | **Conflicts**: `{len(conflicts)}` | **Gaps**: `{len(gaps)}`",
        f"- **Scope Boundary**: {bundle['scope_boundary']}",
        "",
        "## 1. Executive Summary & Screening Protocol",
        "",
        exec_sum,
        "",
        f"- **Inclusion Criteria**: `{proto.get('inclusion_criteria')}`",
        f"- **Exclusion Criteria**: `{proto.get('exclusion_criteria')}`",
        f"- **Abstract-Only Policy**: {proto.get('abstract_only_policy', '')}",
        "",
        "## 2. Corpus-Derived Thematic Synthesis (Reverse-Traceable to `[EV-xx]`)",
        "",
    ]
    for sec in draft_sections:
        if not isinstance(sec, dict):
            continue
        draft_md.append(f"### {sec.get('heading', sec.get('theme_id', 'Theme'))}")
        draft_md.append("")
        for p in sec.get("paragraphs") or []:
            if isinstance(p, dict):
                draft_md.append(str(p.get("paragraph_text") or ""))
                draft_md.append("")
    draft_md.extend(["## 3. Conflicting Evidence & Methodological Tensions", ""])
    for c in conflicts:
        draft_md.append(f"- {c if isinstance(c, str) else json.dumps(c, ensure_ascii=False)}")
    draft_md.extend(["", "## 4. Evidence-Grounded Research Gaps", ""])
    for g in gaps:
        draft_md.append(f"- {g if isinstance(g, str) else json.dumps(g, ensure_ascii=False)}")
    draft_md.extend([
        "",
        "## 5. Traceable Evidence Table",
        "",
        "| EV-ID | Source | Theme | Strength | Polarity | Location | Supported Claim | Verified |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for e in norm_ev:
        draft_md.append(
            f"| `{e['evidence_id']}` | `{e['source_id']}` | `{e.get('theme_id', '')}` | `{e['evidence_strength']}` | "
            f"`{e['polarity']}` | `{e.get('location', '')}` | {str(e.get('supported_claim', ''))[:70]} | `{e['quote_verified']}` |"
        )
    if answer_md.strip():
        draft_md.extend(["", "## 6. Detailed Workorder Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "literature-review-draft.md", "\n".join(draft_md))

    artifacts = [
        "result.json",
        "literature-review-draft.md",
        "evidence-table.csv",
        "screening-log.csv",
        "review-bundle.json",
        "verify_review.py",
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
        "answer_markdown": answer_md.strip() or "\n".join(draft_md[:150]),
        "screening_protocol": proto,
        "screening_records": screen_recs,
        "themes": themes,
        "evidence_table": norm_ev,
        "draft_sections": draft_sections,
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
            "sources_screened": len(screen_recs),
            "evidence_rows": len(norm_ev),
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
        "quotes_verified": f"{quotes_matched}/{quotes_total}",
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | sources={len(screen_recs)} | themes={len(themes)} | evidence={len(norm_ev)} | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Evidence-Anchored Literature Review Synthesis Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory corpus sources, flag abstract-only records, dump 32 KB digest and starter spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit 4-stage review guardrails, calibrate evidence strength, emit verify_review.py and result.json.")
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
