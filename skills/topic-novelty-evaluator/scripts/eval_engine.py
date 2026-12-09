#!/usr/bin/env python3
"""Scientific Topic Selection, Novelty Boundary & Conditional Feasibility Engine (v1.0.0).

Pure Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) delivering 4-pillar
decision-ready topic & novelty evaluations on finite multi-source research corpora:
  1. `init`: Audits `/input/` across PDF/DOCX/MD/TXT/CSV/TSV/JSON/JSONL/BibTeX/XML,
     registers 100% of real sources & records, detects proposal/constraint documents,
     indexes paragraphs for 5-level lossless quote grounding, dumps full 32 KB
     `corpus-digest.md` + exact `case.json` contract, `source-inventory.md`,
     `eval-spec.starter.json`, and early non-overwriting `partial` checkpoint.
  2. `build`: Enforces 10 deterministic guardrails:
     (1) Falsifiable RQ 5-slot decomposition (`research_object`, `key_variables`,
         `comparison_baseline`, `expected_claim`, `falsification_condition`),
     (2) 100% source screening/accounting across all real corpus sources,
     (3) Prior-work comparison matrix completeness + explicit `incomparability_reason`,
     (4) Canonical novelty taxonomy (`method_innovation`/`data_or_resource_innovation`/
         `scenario_transfer`/`conclusion_revision`/`already_covered`) + coverage verdict,
     (5) Conditional feasibility & risk audit (requiring explicit premise status &
         blocking/assumption separation; forbidding unconditional blanket claims),
     (6) Counter-evidence & research gap accounting (anti-confirmation-bias),
     (7) 5-level lossless quote grounding across prior-work & counter-evidence quotes,
     (8) Unnegated overclaim guard blocking global novelty/completeness or completed-
         experiment fabrication,
     (9) Standalone `verify_evaluation.py` independent verifier CLI,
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

ALLOWED_NOVELTY_TYPES = (
    "method_innovation",
    "data_or_resource_innovation",
    "scenario_transfer",
    "conclusion_revision",
    "already_covered",
)
NOVELTY_TYPE_ALIASES = {
    "method_innovation": "method_innovation",
    "method": "method_innovation",
    "方法创新": "method_innovation",
    "data_or_resource_innovation": "data_or_resource_innovation",
    "data_innovation": "data_or_resource_innovation",
    "data": "data_or_resource_innovation",
    "数据创新": "data_or_resource_innovation",
    "scenario_transfer": "scenario_transfer",
    "transfer": "scenario_transfer",
    "application_transfer": "scenario_transfer",
    "场景迁移": "scenario_transfer",
    "conclusion_revision": "conclusion_revision",
    "revision": "conclusion_revision",
    "结论修正": "conclusion_revision",
    "already_covered": "already_covered",
    "covered": "already_covered",
    "duplicate": "already_covered",
    "已被覆盖": "already_covered",
}

ALLOWED_COVERAGE_VERDICTS = (
    "novel_within_corpus",
    "partially_covered",
    "already_covered",
    "unverifiable_in_corpus",
)
COVERAGE_ALIASES = {
    "novel_within_corpus": "novel_within_corpus",
    "novel": "novel_within_corpus",
    "partially_covered": "partially_covered",
    "partial": "partially_covered",
    "already_covered": "already_covered",
    "covered": "already_covered",
    "unverifiable_in_corpus": "unverifiable_in_corpus",
    "unverifiable": "unverifiable_in_corpus",
}

ALLOWED_PREMISE_STATUS = (
    "verified_from_input",
    "explicit_assumption",
    "blocking_constraint",
    "missing_prerequisite",
)
ALLOWED_FEASIBILITY_VERDICTS = (
    "conditionally_feasible",
    "high_risk_needs_redesign",
    "infeasible_under_constraints",
    "insufficient_information",
)
ALLOWED_SCREEN_STATUS = ("included", "excluded", "background_only")

YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bglobal\s+(?:novelty|completeness|first)\s+(?:proven|verified|confirmed|established|guaranteed)\b"
    r"|\bno\s+prior\s+work\s+anywhere\s+in\s+the\s+world\b"
    r"|\bcompleted\s+(?:physical|wet-lab|clinical|pilot)\s+experiments?\s+(?:confirmed|verified|demonstrated)\b"
    r"|\b100%\s+(?:feasible|guaranteed|novel)\b"
    r"|全球首次且尚无人研究|已完成全部实体实验验证|技术路线完全可行无任何前提风险"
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
                out.append({
                    "source_id": sid,
                    "title": lm.get("title") or lm.get("paper_title") or sid,
                    "year": lm.get("year") or "",
                    "doi": lm.get("doi") or "",
                    "source_file": rel,
                    "text_excerpt": (lm.get("abstract") or lm.get("summary") or lm.get("notes") or "")[:1200],
                })
        except Exception:
            pass
    elif ext == ".json":
        try:
            obj = json.loads(txt)
            items = obj if isinstance(obj, list) else next((obj[k] for k in ("records", "sources", "papers", "literature", "candidates") if isinstance(obj, dict) and isinstance(obj.get(k), list)), [])
            for i, row in enumerate(items, start=1):
                if not isinstance(row, dict):
                    continue
                sid = str(row.get("record_id") or row.get("source_id") or row.get("paper_id") or row.get("id") or f"{path.stem}-J{i:02d}")
                title = str(row.get("title") or row.get("paper_title") or sid)
                out.append({
                    "source_id": sid,
                    "title": title,
                    "year": str(row.get("year") or ""),
                    "doi": str(row.get("doi") or ""),
                    "source_file": rel,
                    "text_excerpt": str(row.get("abstract") or row.get("summary") or row.get("text") or "")[:1200],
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
    task_md_path = input_dir / "task.md"
    task_md = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path.exists() else ""

    inventory: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    proposal_docs: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    unreadable_files: list[dict[str, Any]] = []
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
        rec = {
            "source_rel": rel,
            "ext": p.suffix.lower(),
            "bytes": p.stat().st_size,
            "sha256": sha,
            "readable": readable,
            "issue": issue,
            "paragraph_count": len(paras),
        }
        inventory.append(rec)
        if not readable:
            unreadable_files.append(rec)
            continue
        paragraphs.extend(paras)

        is_proposal = bool(re.search(r"proposal|constraint|scenario|protocol|workorder|brief|idea|topic|query", rel, re.I))
        t_recs = _extract_table_records(p, rel, txt)
        if t_recs:
            for tr in t_recs:
                sid = _uid(tr["source_id"])
                sources.append({**tr, "source_id": sid, "is_proposal_doc": False})
                paragraphs.append({
                    "paragraph_id": f"{sid}#REC",
                    "source_id": sid,
                    "section": f"Record:{rel}",
                    "page": None,
                    "text": f"Title: {tr['title']}\nYear: {tr['year']} DOI: {tr['doi']}\n{tr['text_excerpt']}",
                })
        elif is_proposal:
            proposal_docs.append({"source_rel": rel, "text": txt})
        else:
            sid = _uid(p.stem)
            lines = [ln.strip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("[Page")]
            title = (lines[0].lstrip("#").strip() if lines else p.stem)[:180]
            ym = YEAR_RE.findall(rel + " " + txt[:1500])
            dm = DOI_RE.search(txt[:4000])
            sources.append({
                "source_id": sid,
                "title": title,
                "year": str(max(int(y) for y in ym)) if ym else "",
                "doi": dm.group(1).rstrip(".,;)") if dm else "",
                "source_file": rel,
                "text_excerpt": re.sub(r"\s+", " ", txt[:1600]).strip(),
                "is_proposal_doc": False,
            })

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "files_count": len(inventory),
        "sources_count": len(sources),
        "proposal_docs_count": len(proposal_docs),
        "paragraphs_count": len(paragraphs),
        "inventory": inventory,
        "sources": sources,
        "unreadable_files": unreadable_files,
        "paragraphs": paragraphs,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # 32 KB sweet-spot corpus-digest.md
    digest = [
        f"# Topic Selection & Novelty Evaluation Corpus Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract & Proposal Scenario",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        f"## Corpus Overview ({len(inventory)} files | {len(sources)} literature sources | {len(proposal_docs)} proposal/constraint docs | {len(unreadable_files)} unreadable)",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2200], ""])
    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    for pd in proposal_docs:
        rem = max(0, budget - cur_len - 10000)
        if rem > 300:
            sec = f"## Proposal / Constraint Document: `{pd['source_rel']}`\n```\n{pd['text'][:min(5000, rem)]}\n```\n"
            digest.append(sec)
            cur_len += len(sec)
    digest.append("## Literature Sources & Excerpts")
    for s in sources:
        blk = (
            f"### `{s['source_id']}` — {s['title']}\n"
            f"- File: `{s['source_file']}` | Year: `{s['year']}` | DOI: `{s['doi']}`\n"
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
        "| source_id | year | doi | file | title |",
        "|---|---:|---|---|---|",
    ]
    for s in sources:
        inv_md.append(f"| `{s['source_id']}` | {s['year'] or 'N/A'} | `{s['doi'] or 'N/A'}` | `{s['source_file']}` | {s['title'][:80]} |")
    write_text_lf(work_dir / "source-inventory.md", "\n".join(inv_md))

    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "scope_boundary": "Bounded finite corpus and explicit proposal/constraint scenario only; neither global literature completeness/novelty nor completed physical experiments are claimed.",
        "executive_summary": "",
        "rq_decomposition": {
            "raw_idea": "",
            "research_object": "",
            "key_variables": "",
            "comparison_baseline": "",
            "expected_claim": "",
            "falsification_condition": "",
            "scope_constraints": "",
        },
        "source_screening": [
            {"source_id": s["source_id"], "source_file": s["source_file"], "screen_status": "included", "reason": ""}
            for s in sources
        ],
        "prior_work_matrix": [
            {
                "source_id": s["source_id"],
                "task_object": "",
                "method": "",
                "data_or_material": "",
                "evaluation_metric": "",
                "key_finding": "",
                "incomparability_reason": "",
                "location": "",
                "evidence_quote": "",
            }
            for s in sources[:3]
        ],
        "novelty_claims": [
            {
                "claim_id": "NOV-01",
                "proposed_claim": "",
                "novelty_type": "method_innovation",
                "coverage_verdict": "partially_covered",
                "closest_prior_source_ids": [sources[0]["source_id"]] if sources else [],
                "delta_boundary": "",
                "evidence_quote": "",
                "rationale": "",
            }
        ],
        "feasibility_assessment": {
            "overall_verdict": "conditionally_feasible",
            "conditions_for_success": [],
            "premises": [
                {
                    "dimension": "data",
                    "premise_statement": "",
                    "premise_status": "explicit_assumption",
                    "source_or_basis": "",
                    "failure_risk": "",
                    "mitigation": "",
                }
            ],
        },
        "conflicting_evidence": [],
        "research_gaps": [],
        "exceptions": [
            {"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."}
            for u in unreadable_files
        ],
        "uncertainties": [
            "Bounded corpus only; absence of a study in the provided sources does not prove global novelty, and no completed experiments are claimed."
        ],
        "change_log": [
            "Indexed all corpus sources and proposal/constraint documents; initialized 4-pillar topic evaluation starter."
        ],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "eval-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "executive_summary": f"Indexed {len(sources)} literature sources and {len(proposal_docs)} proposal/constraint docs across {len(inventory)} files. Awaiting 4-pillar topic & novelty evaluation build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; 4-pillar evaluation not yet finalized."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | files={len(inventory)} | sources={len(sources)} | proposals={len(proposal_docs)} | unreadable={len(unreadable_files)}")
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


def _emit_verify_evaluation_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verifier for 4-pillar scientific topic & novelty evaluation deliverables.

Usage:
  python3 verify_evaluation.py [--bundle evaluation-bundle.json]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify 4-pillar completeness, source accounting, novelty boundaries, and feasibility premises.")
    ap.add_argument("--bundle", default=str(pathlib.Path(__file__).resolve().parent / "evaluation-bundle.json"))
    args = ap.parse_args()
    b = json.loads(pathlib.Path(args.bundle).read_text(encoding="utf-8"))
    errors = []

    rq = b.get("rq_decomposition") or {}
    for k in ("research_object", "key_variables", "comparison_baseline", "expected_claim", "falsification_condition"):
        if not str(rq.get(k) or "").strip():
            errors.append(f"Missing RQ slot: {k}")

    if not (b.get("prior_work_matrix") or []):
        errors.append("Empty prior_work_matrix")
    if not (b.get("novelty_claims") or []):
        errors.append("Empty novelty_claims")
    fa = b.get("feasibility_assessment") or {}
    if not (fa.get("premises") or []):
        errors.append("Empty feasibility premises")
    if fa.get("overall_verdict") == "conditionally_feasible" and not (fa.get("conditions_for_success") or []):
        errors.append("conditionally_feasible verdict missing explicit conditions_for_success")

    unverified_quotes = [x["source_id"] for x in (b.get("prior_work_matrix") or []) if x.get("evidence_quote") and not x.get("quote_verified")]
    if unverified_quotes:
        errors.append(f"Unverified prior-work quotes on: {unverified_quotes}")

    print(f"VERIFY_EVALUATION | sources_screened={len(b.get('source_screening') or [])} | matrix={len(b.get('prior_work_matrix') or [])} | novelty={len(b.get('novelty_claims') or [])} | premises={len(fa.get('premises') or [])} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_evaluation.py", script)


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

    # 1. Falsifiable RQ 5-slot decomposition
    rq = spec.get("rq_decomposition") or {}
    rq_slots = ("research_object", "key_variables", "comparison_baseline", "expected_claim", "falsification_condition")
    missing_rq = [k for k in rq_slots if len(str(rq.get(k) or "").strip()) < 6]
    if missing_rq:
        warnings.append(f"[rq] missing or too-brief falsifiable RQ slot(s): {missing_rq}")

    # 2. 100% source screening coverage
    screen_list = list(spec.get("source_screening") or [])
    seen_screen = set()
    bad_screen = 0
    for sc in screen_list:
        if not isinstance(sc, dict):
            continue
        sid = str(sc.get("source_id") or "").strip()
        if sid:
            seen_screen.add(sid)
        st = str(sc.get("screen_status") or "").strip().lower()
        if st not in ALLOWED_SCREEN_STATUS:
            bad_screen += 1
            warnings.append(f"[screen:{sid}] invalid screen_status={st!r}")
    missing_sources = sorted(set(idx_sources.keys()) - seen_screen)
    if missing_sources:
        warnings.append(f"[coverage] source(s) omitted from source_screening[]: {missing_sources[:10]}")

    # 3. Prior-work matrix + 5-level quote grounding
    quotes_total, quotes_matched = 0, 0
    matrix_issues = 0
    norm_matrix: list[dict[str, Any]] = []
    for row in spec.get("prior_work_matrix") or []:
        if not isinstance(row, dict):
            continue
        sid = str(row.get("source_id") or "").strip()
        sf = (idx_sources.get(sid) or {}).get("source_file", "")
        for req_f in ("task_object", "method", "evaluation_metric", "key_finding"):
            if not str(row.get(req_f) or "").strip():
                matrix_issues += 1
                warnings.append(f"[matrix:{sid}] missing field {req_f}")
        qt = str(row.get("evidence_quote") or "").strip()
        g = _ground_quote(qt, paragraphs, sid, sf) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[matrix:{sid}] evidence_quote ungrounded: {qt[:60]!r}")
        norm_matrix.append({
            **row,
            "source_id": sid,
            "evidence_quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
            "quote_match_level": g["level"] or "",
            "matched_paragraph_id": g["matched_pid"],
        })
    if not norm_matrix:
        matrix_issues += 1
        warnings.append("[matrix] prior_work_matrix[] is empty")

    # 4. Novelty boundary classification
    novelty_issues = 0
    norm_novelty: list[dict[str, Any]] = []
    for nc in spec.get("novelty_claims") or []:
        if not isinstance(nc, dict):
            continue
        cid = str(nc.get("claim_id") or f"NOV-{len(norm_novelty) + 1:02d}")
        ntype = NOVELTY_TYPE_ALIASES.get(str(nc.get("novelty_type") or "").strip().lower())
        cverd = COVERAGE_ALIASES.get(str(nc.get("coverage_verdict") or "").strip().lower())
        if ntype not in ALLOWED_NOVELTY_TYPES:
            novelty_issues += 1
            warnings.append(f"[{cid}] invalid novelty_type={nc.get('novelty_type')!r}")
            ntype = "scenario_transfer"
        if cverd not in ALLOWED_COVERAGE_VERDICTS:
            novelty_issues += 1
            warnings.append(f"[{cid}] invalid coverage_verdict={nc.get('coverage_verdict')!r}")
            cverd = "unverifiable_in_corpus"
        if ntype == "already_covered" and cverd == "novel_within_corpus":
            novelty_issues += 1
            warnings.append(f"[{cid}] contradictory novelty_type='already_covered' with coverage_verdict='novel_within_corpus'")
        if not str(nc.get("delta_boundary") or "").strip():
            novelty_issues += 1
            warnings.append(f"[{cid}] missing delta_boundary explaining exact boundary vs closest prior work")
        qt = str(nc.get("evidence_quote") or "").strip()
        closest = list(nc.get("closest_prior_source_ids") or [])
        g = _ground_quote(qt, paragraphs, str(closest[0]) if closest else "") if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{cid}] novelty evidence_quote ungrounded: {qt[:60]!r}")
        norm_novelty.append({
            **nc,
            "claim_id": cid,
            "novelty_type": ntype,
            "coverage_verdict": cverd,
            "evidence_quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
        })
    if not norm_novelty:
        novelty_issues += 1
        warnings.append("[novelty] novelty_claims[] is empty")

    # 5. Conditional feasibility & risk audit
    fa = spec.get("feasibility_assessment") or {}
    feas_issues = 0
    f_verdict = str(fa.get("overall_verdict") or "").strip().lower()
    if f_verdict not in ALLOWED_FEASIBILITY_VERDICTS:
        feas_issues += 1
        warnings.append(f"[feasibility] invalid overall_verdict={f_verdict!r}; expected one of {ALLOWED_FEASIBILITY_VERDICTS}")
    premises = list(fa.get("premises") or [])
    if not premises:
        feas_issues += 1
        warnings.append("[feasibility] premises[] is empty")
    for pi, pr in enumerate(premises, start=1):
        if not isinstance(pr, dict):
            continue
        pst = str(pr.get("premise_status") or "").strip().lower()
        if pst not in ALLOWED_PREMISE_STATUS:
            feas_issues += 1
            warnings.append(f"[feasibility:P{pi}] invalid premise_status={pst!r}")
        if not str(pr.get("failure_risk") or "").strip():
            feas_issues += 1
            warnings.append(f"[feasibility:P{pi}] missing failure_risk")
    if f_verdict == "conditionally_feasible" and not (fa.get("conditions_for_success") or []):
        feas_issues += 1
        warnings.append("[feasibility] conditionally_feasible requires non-empty conditions_for_success[]")

    # 6. Counter-evidence & research gaps
    conflicts = list(spec.get("conflicting_evidence") or [])
    norm_conflicts: list[dict[str, Any]] = []
    for cf in conflicts:
        if not isinstance(cf, dict):
            continue
        qt = str(cf.get("evidence_quote") or "").strip()
        sid = str(cf.get("source_id") or "").strip()
        g = _ground_quote(qt, paragraphs, sid, (idx_sources.get(sid) or {}).get("source_file", "")) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[conflict:{sid}] quote ungrounded: {qt[:60]!r}")
        norm_conflicts.append({**cf, "evidence_quote": g["snapped_quote"] if g["matched"] else qt, "quote_verified": g["matched"]})

    gaps = list(spec.get("research_gaps") or [])
    if not norm_conflicts:
        warnings.append("[counter_evidence] conflicting_evidence[] is empty (register opposing findings or explicitly document zero conflict found in corpus)")
    if not gaps:
        warnings.append("[gaps] research_gaps[] is empty")

    # 7. Overclaim guard
    blob = "\n".join([
        str(spec.get("executive_summary") or ""),
        answer_md,
        " ".join(str(x.get("rationale") or "") for x in norm_novelty),
        json.dumps(fa, ensure_ascii=False),
    ])
    overclaims = _has_unnegated_overclaim(blob)
    if overclaims:
        warnings.append(f"[overclaim] unnegated global-novelty/completed-experiment overclaim(s): {overclaims[:5]}")

    # 8. Unreadable quarantine
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["falsifiable_rq_5slots"] = "PASS" if not missing_rq else "WARN"
    checks["source_screening_100pct"] = "PASS" if (not missing_sources and bad_screen == 0) else "WARN"
    checks["prior_work_matrix_complete"] = "PASS" if matrix_issues == 0 else "WARN"
    checks["novelty_boundary_taxonomy"] = "PASS" if novelty_issues == 0 else "WARN"
    checks["conditional_feasibility_audit"] = "PASS" if feas_issues == 0 else "WARN"
    checks["counter_evidence_and_gaps"] = "PASS" if (bool(norm_conflicts) and bool(gaps)) else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["bounded_scope_no_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Write CSV / JSON / Verifier / Report
    _write_csv_lf(output_dir / "prior-work-matrix.csv", [
        "source_id", "task_object", "method", "data_or_material", "evaluation_metric",
        "key_finding", "incomparability_reason", "location", "evidence_quote", "quote_verified",
    ], norm_matrix)
    _write_csv_lf(output_dir / "novelty-and-feasibility.csv", [
        "section", "item_id", "category_or_dimension", "verdict_or_status",
        "closest_or_basis", "boundary_or_risk", "mitigation_or_rationale",
    ], [
        {
            "section": "novelty",
            "item_id": n["claim_id"],
            "category_or_dimension": n["novelty_type"],
            "verdict_or_status": n["coverage_verdict"],
            "closest_or_basis": "; ".join(str(x) for x in (n.get("closest_prior_source_ids") or [])),
            "boundary_or_risk": n.get("delta_boundary", ""),
            "mitigation_or_rationale": n.get("rationale", ""),
        }
        for n in norm_novelty
    ] + [
        {
            "section": "feasibility",
            "item_id": f"PREM-{i:02d}",
            "category_or_dimension": p.get("dimension", ""),
            "verdict_or_status": p.get("premise_status", ""),
            "closest_or_basis": p.get("source_or_basis", ""),
            "boundary_or_risk": p.get("failure_risk", ""),
            "mitigation_or_rationale": p.get("mitigation", ""),
        }
        for i, p in enumerate(premises, start=1) if isinstance(p, dict)
    ])

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    bundle = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "scope_boundary": spec.get("scope_boundary", ""),
        "rq_decomposition": rq,
        "source_screening": screen_list,
        "prior_work_matrix": norm_matrix,
        "novelty_claims": norm_novelty,
        "feasibility_assessment": fa,
        "conflicting_evidence": norm_conflicts,
        "research_gaps": gaps,
        "exceptions": exc_list,
    }
    write_json_lf(output_dir / "evaluation-bundle.json", bundle)
    _emit_verify_evaluation_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Completed 4-pillar topic & novelty evaluation across {len(screen_list)} screened sources, "
        f"{len(norm_matrix)} prior-work comparisons, {len(norm_novelty)} novelty boundary verdicts, "
        f"and feasibility verdict '{f_verdict}' ({len(premises)} premises audited). Bounded corpus only."
    )).strip()

    rep = [
        f"# Scientific Topic Selection & Novelty Evaluation Report — `{cid_str}`",
        "",
        f"- **Screened Sources**: `{len(screen_list)}` | **Prior-Work Matrix Rows**: `{len(norm_matrix)}` | **Novelty Claims**: `{len(norm_novelty)}` | **Feasibility Verdict**: **`{f_verdict}`** | **Verified Quotes**: `{quotes_matched}/{quotes_total}`",
        f"- **Scope Boundary**: {bundle['scope_boundary']}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Falsifiable Research Question Decomposition",
        "",
        f"- **Research Object**: {rq.get('research_object', '')}",
        f"- **Key Variables**: {rq.get('key_variables', '')}",
        f"- **Comparison Baseline**: {rq.get('comparison_baseline', '')}",
        f"- **Expected Claim**: {rq.get('expected_claim', '')}",
        f"- **Falsification Condition**: {rq.get('falsification_condition', '')}",
        f"- **Scope Constraints**: {rq.get('scope_constraints', '')}",
        "",
        "## 3. Prior-Work Comparison Matrix",
        "",
        "| Source | Task/Object | Method | Metric | Key Finding | Incomparability Note | Quote Verified |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in norm_matrix:
        rep.append(
            f"| `{m['source_id']}` | {str(m.get('task_object', ''))[:45]} | {str(m.get('method', ''))[:45]} | "
            f"{str(m.get('evaluation_metric', ''))[:35]} | {str(m.get('key_finding', ''))[:65]} | "
            f"{str(m.get('incomparability_reason', ''))[:50]} | `{m['quote_verified']}` |"
        )
    rep.extend(["", "## 4. Novelty Boundary Verdicts", ""])
    for n in norm_novelty:
        rep.append(f"- **`{n['claim_id']}`** [`{n['novelty_type']}` / **`{n['coverage_verdict']}`**] vs `{n.get('closest_prior_source_ids')}`: {n.get('proposed_claim', '')} — **Boundary**: {n.get('delta_boundary', '')}")
    rep.extend(["", f"## 5. Conditional Feasibility & Risk Audit (`{f_verdict}`)", ""])
    for cond in fa.get("conditions_for_success") or []:
        rep.append(f"- **Required Condition**: {cond}")
    for p in premises:
        if isinstance(p, dict):
            rep.append(f"- **`{p.get('dimension')}`** [`{p.get('premise_status')}`]: {p.get('premise_statement')} | Risk: {p.get('failure_risk')} | Mitigation: {p.get('mitigation')}")
    rep.extend(["", "## 6. Counter-Evidence & Evidence-Grounded Research Gaps", ""])
    for c in norm_conflicts:
        rep.append(f"- **Counter-Evidence** (`{c.get('source_id')}`): {c.get('conflict_summary', '')} | Resolution: {c.get('impact_on_proposal', '')}")
    for g in gaps:
        rep.append(f"- **Research Gap**: {g if isinstance(g, str) else json.dumps(g, ensure_ascii=False)}")
    if answer_md.strip():
        rep.extend(["", "## 7. Detailed Evaluation Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "topic-evaluation-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "topic-evaluation-report.md",
        "prior-work-matrix.csv",
        "novelty-and-feasibility.csv",
        "evaluation-bundle.json",
        "verify_evaluation.py",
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
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "rq_decomposition": rq,
        "source_screening": screen_list,
        "prior_work_matrix": norm_matrix,
        "novelty_claims": norm_novelty,
        "feasibility_assessment": fa,
        "conflicting_evidence": norm_conflicts,
        "research_gaps": gaps,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "sources_screened": len(screen_list),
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
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | sources={len(screen_list)} | matrix={len(norm_matrix)} | novelty={len(norm_novelty)} | verdict={f_verdict} | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scientific Topic Selection, Novelty Boundary & Feasibility Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory corpus sources & proposals, dump 32 KB digest and starter spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit 4-pillar topic evaluation guardrails, ground quotes, emit verify_evaluation.py and result.json.")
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
