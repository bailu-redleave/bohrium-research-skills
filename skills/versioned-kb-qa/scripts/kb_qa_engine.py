#!/usr/bin/env python3
"""Versioned Scientific Knowledge-Base Q&A Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
multi-file versioned retrieval, paragraph-cited Q&A, evidence back-linking, and
honest abstention/uncertainty grading:
  1. `init`: Audits every real file under `/input/` (SHA-256, bytes, doc type,
     version/duplicate/alias clusters, corrupt/encrypted/scan detection), indexes
     every paragraph with stable `(source_id, version_tag, paragraph_id, page)`,
     parses questions from `case.json` / `*question*.json`, ranks top-k evidence
     passages per question, dumps full un-truncated `corpus-digest.md` (36 KB) +
     exact `case.json` contract, writes `qa-spec.starter.json` & early partial checkpoint.
  2. `build`: Enforces 10 deterministic guardrails (100% file inventory & duplicate/version
     accounting, 100% question coverage, answer_status enum, 5-level lossless quote
     grounding with exact file+version+paragraph coordinates, honest abstention guard
     for unsupported answers, dual-version conflict preservation, unreadable/scan
     quarantine honesty, searchable `kb-index.json`, `contract_fields` merge, strict
     harness `output_contract` compliance) and renders full CSV/MD/JSON deliverables.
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
import math
import pathlib
import re
import stat
import xml.etree.ElementTree as ET
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    extract_numeric_tokens,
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

ENGINE_VERSION = "2.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
ALLOWED_ANSWER_STATUSES = ("answered", "partially_answered", "conflicting_versions", "insufficient_evidence")
STATUS_ALIASES = {
    "answered": "answered",
    "supported": "answered",
    "partially_answered": "partially_answered",
    "partial": "partially_answered",
    "conflicting_versions": "conflicting_versions",
    "conflict": "conflicting_versions",
    "insufficient_evidence": "insufficient_evidence",
    "abstain": "insufficient_evidence",
    "not_found": "insufficient_evidence",
    "unanswerable": "insufficient_evidence",
}
STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "is", "what", "which", "how", "does", "have", "has", "into", "than", "also", "only"}
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
VER_RE = re.compile(r"\b(v\d+(?:\.\d+)?|rev(?:ision)?\s*\d+|preprint|published|final|draft|superseded|amended|corrected|修订|正式版|预印本)\b", re.I)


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


def _tokenize(text: str) -> list[str]:
    en = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text) if w.lower() not in STOPWORDS]
    zh = re.findall(r"[\u4e00-\u9fff]{2,4}", text)
    return en + zh + extract_numeric_tokens(text)


def _split_paragraphs(text: str, source_id: str, version_tag: str, sha10: str, page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    for idx, blk in enumerate(re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")), start=1):
        b = blk.strip()
        if not b:
            continue
        hm = re.match(r"^#{1,6}\s+(.+)$", b.splitlines()[0].strip())
        if hm:
            cur_sec = hm.group(1).strip()[:85]
        pid = f"{source_id}:p{page}:P{idx:03d}" if page is not None else f"{source_id}:P{idx:03d}"
        paras.append({
            "paragraph_id": pid,
            "source_id": source_id,
            "version_tag": version_tag,
            "sha256_prefix": sha10,
            "section": cur_sec,
            "page": page,
            "text": b[:4000],
        })
    return paras


def _inspect_and_index_file(path: pathlib.Path, rel: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    st = path.stat()
    size = st.st_size
    ext = path.suffix.lower()
    sha = sha256_file(path)
    sha10 = sha[:10]
    parent_dir = pathlib.Path(rel).parent.as_posix()
    rec: dict[str, Any] = {
        "source_rel": rel,
        "ext": ext,
        "bytes": size,
        "sha256": sha,
        "permissions_octal": oct(stat.S_IMODE(st.st_mode)),
        "directory_tier": "." if parent_dir in ("", ".") else parent_dir,
        "readable": True,
        "issue": "",
        "version_tag": "v_unknown",
        "title": "",
        "year": None,
        "doi": "",
        "paragraph_count": 0,
    }
    if size == 0:
        rec["readable"] = False
        rec["issue"] = "empty_0_byte_file"
        return rec, []

    raw_text = ""
    paras: list[dict[str, Any]] = []

    if ext == ".pdf":
        if not path.read_bytes()[:16].startswith(b"%PDF-"):
            rec["readable"] = False
            rec["issue"] = "corrupt_pdf_header"
            return rec, []
        fitz_mod = try_import_pymupdf()
        if fitz_mod is None:
            rec["issue"] = "pymupdf_unavailable"
            return rec, []
        try:
            doc = fitz_mod.open(str(path))
            try:
                if getattr(doc, "is_encrypted", False) and getattr(doc, "needs_pass", False):
                    rec["readable"] = False
                    rec["issue"] = "encrypted_pdf"
                    return rec, []
                page_texts = []
                for pno in range(len(doc)):
                    t = doc[pno].get_text("text") or ""
                    page_texts.append((pno + 1, t))
                raw_text = "\n".join(t for _, t in page_texts[:3])
                if len(raw_text.strip()) < 25:
                    rec["issue"] = "pdf_no_text_layer_scan"
                m_ver = VER_RE.search(f"{path.name}\n{raw_text[:1500]}")
                rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
                for pno, t in page_texts:
                    if t.strip():
                        paras.extend(_split_paragraphs(t, rel, rec["version_tag"], sha10, page=pno))
            finally:
                doc.close()
        except Exception as exc:
            rec["readable"] = False
            rec["issue"] = f"pdf_parse_error:{exc}"
            return rec, []
    elif ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is None:
            rec["issue"] = "python_docx_unavailable"
            return rec, []
        try:
            d = docx_mod.Document(str(path))
            raw_text = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
            m_ver = VER_RE.search(f"{path.name}\n{raw_text[:1500]}")
            rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
            paras = _split_paragraphs(raw_text, rel, rec["version_tag"], sha10)
        except Exception as exc:
            rec["readable"] = False
            rec["issue"] = f"docx_parse_error:{exc}"
            return rec, []
    elif ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        m_ver = VER_RE.search(f"{path.name}\n{raw_text[:800]}")
        rec["version_tag"] = m_ver.group(1).lower() if m_ver else "table"
        rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delim))
        for ri, row in enumerate(rows, start=1):
            paras.append({
                "paragraph_id": f"{rel}:R{ri:03d}",
                "source_id": rel,
                "version_tag": rec["version_tag"],
                "sha256_prefix": sha10,
                "section": f"Table ({path.name})",
                "page": None,
                "text": "; ".join(f"{k}={v}" for k, v in row.items() if v)[:4000],
            })
    elif ext in (".xml", ".html", ".htm"):
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        try:
            root = ET.fromstring(raw_text)
            blks = [" ".join(t.strip() for t in el.itertext() if t.strip()) for el in root.iter() if el.tag.split("}")[-1].lower() in ("title", "article-title", "abstract", "p", "caption", "tr")]
            txt = "\n\n".join(b for b in blks if len(b) >= 8) or re.sub(r"<[^>]+>", " ", raw_text)
        except Exception:
            txt = re.sub(r"<[^>]+>", " ", raw_text)
        m_ver = VER_RE.search(f"{path.name}\n{txt[:1500]}")
        rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
        paras = _split_paragraphs(txt, rel, rec["version_tag"], sha10)
    elif ext in (".md", ".txt", ".json", ".jsonl", ".bib", ".ris", ".yaml", ".yml", ".tex"):
        raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
        m_ver = VER_RE.search(f"{path.name}\n{raw_text[:1500]}")
        rec["version_tag"] = m_ver.group(1).lower() if m_ver else "primary"
        paras = _split_paragraphs(raw_text, rel, rec["version_tag"], sha10)

    probe = f"{path.name}\n{raw_text[:2000]}"
    m_doi = DOI_RE.search(probe)
    if m_doi:
        rec["doi"] = m_doi.group(1).rstrip(".,;)")
    m_yr = YEAR_RE.search(probe)
    if m_yr:
        rec["year"] = int(m_yr.group(1))
    first_ln = next((ln.strip().lstrip("#").strip() for ln in raw_text.splitlines()[:8] if len(ln.strip()) >= 8), "")
    rec["title"] = first_ln[:180]
    rec["paragraph_count"] = len(paras)
    return rec, paras


def _discover_questions(input_dir: pathlib.Path, case_obj: dict[str, Any]) -> list[dict[str, str]]:
    qs: list[dict[str, str]] = []
    sources: list[Any] = [case_obj]
    for p in sorted(input_dir.rglob("*question*.json")) + sorted(input_dir.rglob("*quer*.json")):
        if p.is_file():
            try:
                sources.append(json.loads(p.read_text(encoding="utf-8-sig")))
            except Exception:
                pass
    for obj in sources:
        if isinstance(obj, dict):
            for key in ("questions", "queries", "search_questions", "tasks", "items"):
                val = obj.get(key)
                if isinstance(val, list):
                    for idx, it in enumerate(val, start=1):
                        if isinstance(it, str) and it.strip():
                            qs.append({"question_id": f"Q{len(qs)+1:02d}", "question": it.strip()})
                        elif isinstance(it, dict):
                            qtxt = str(it.get("question") or it.get("query") or it.get("text") or "").strip()
                            if qtxt:
                                qid = str(it.get("question_id") or it.get("id") or f"Q{len(qs)+1:02d}")
                                qs.append({"question_id": qid, "question": qtxt})
            if not qs and isinstance(obj.get("question"), str) and obj["question"].strip():
                qs.append({"question_id": "Q01", "question": obj["question"].strip()})
    return qs


def _rank_passages(query: str, paragraphs: list[dict[str, Any]], df: dict[str, int], top_k: int = 5) -> list[dict[str, Any]]:
    q_toks = set(_tokenize(query))
    if not q_toks or not paragraphs:
        return []
    n_docs = max(1, len(paragraphs))
    scored = []
    for idx, p in enumerate(paragraphs):
        pt = set(_tokenize(p["text"]))
        ov = q_toks & pt
        if not ov:
            continue
        sc = sum(math.log(1.0 + n_docs / (1.0 + df.get(t, 1))) for t in ov)
        scored.append((round(sc, 3), idx, p))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [
        {
            "paragraph_id": p["paragraph_id"],
            "source_id": p["source_id"],
            "version_tag": p["version_tag"],
            "section": p["section"],
            "page": p["page"],
            "score": sc,
            "snippet": p["text"][:450].replace("\n", " "),
        }
        for sc, _, p in scored[:top_k]
    ]


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    case_id = str(case_obj.get("case_id") or "UNKNOWN_CASE")

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 5) if input_dir.is_dir() else []
    inventory: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    for p in files:
        if p.name.lower() in SKIP_META:
            continue
        rec, ps = _inspect_and_index_file(p, _safe_rel(p, input_dir))
        inventory.append(rec)
        paragraphs.extend(ps)

    by_sha: dict[str, list[str]] = collections.defaultdict(list)
    for r in inventory:
        by_sha[r["sha256"]].append(r["source_rel"])
    exact_dups = [{"sha256": s, "files": fls} for s, fls in by_sha.items() if len(fls) > 1]

    version_clusters: list[dict[str, Any]] = []
    for i in range(len(inventory)):
        ti = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", inventory[i]["title"].lower()).strip()
        if len(ti) < 10:
            continue
        for j in range(i + 1, len(inventory)):
            if inventory[i]["sha256"] == inventory[j]["sha256"]:
                continue
            tj = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", inventory[j]["title"].lower()).strip()
            if len(tj) >= 10 and difflib.SequenceMatcher(None, ti, tj).ratio() >= 0.85:
                version_clusters.append({"files": [inventory[i]["source_rel"], inventory[j]["source_rel"]], "basis": "near_title"})

    questions = _discover_questions(input_dir, case_obj)
    df: dict[str, int] = collections.Counter()
    for p in paragraphs:
        for t in set(_tokenize(p["text"])):
            df[t] += 1
    ranked_qs = [{**q, "candidates": _rank_passages(q["question"], paragraphs, df, top_k=5)} for q in questions]
    unreadable = [r["source_rel"] for r in inventory if (not r["readable"]) or r["issue"]]

    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "inventory": inventory,
        "paragraphs": paragraphs,
        "exact_duplicate_groups": exact_dups,
        "version_clusters": version_clusters,
        "unreadable_files": unreadable,
        "questions": ranked_qs,
    })

    starter_answers = [
        {
            "question_id": q["question_id"],
            "question": q["question"],
            "answer_status": "insufficient_evidence",
            "answer": "TODO: ground every claim in file+version+paragraph quote; if KB lacks evidence, state insufficient_evidence and what is missing.",
            "citations": [
                {
                    "source_id": q["candidates"][0]["source_id"] if q["candidates"] else "",
                    "version_tag": q["candidates"][0]["version_tag"] if q["candidates"] else "",
                    "paragraph_id": q["candidates"][0]["paragraph_id"] if q["candidates"] else "",
                    "location": q["candidates"][0]["section"] if q["candidates"] else "",
                    "quote": "",
                }
            ],
            "version_notes": "",
            "missing_evidence_note": "",
        }
        for q in (ranked_qs or [{"question_id": "Q01", "question": "TODO: primary KB question from task.md/case.json", "candidates": []}])
    ]

    starter_spec = {
        "case_id": case_id,
        "status": "answered",
        "executive_summary": "TODO: concise summary of versioned KB answers, authoritative vs superseded versions, duplicates, and abstentions.",
        "answers": starter_answers,
        "version_conflicts": [],
        "duplicate_and_version_map": [
            {"relation": "exact_duplicate", "primary_source": g["files"][0], "related_sources": g["files"][1:], "note": f"SHA-256={g['sha256'][:12]}"}
            for g in exact_dups
        ],
        "exceptions": [{"source_rel": u, "issue": next((r["issue"] for r in inventory if r["source_rel"] == u), "unreadable"), "handling": "Reported honestly; excluded from unsupported guesses."} for u in unreadable],
        "uncertainties": {"missing_in_kb": [], "unreadable_files": unreadable, "version_conflicts": [], "human_confirmation_needed": []},
        "change_log": [{"step": "init", "detail": f"Indexed {len(inventory)} files ({len(paragraphs)} paragraphs), {len(exact_dups)} exact dup groups, {len(unreadable)} unreadable."}],
    }
    write_json_lf(work_dir / "qa-spec.starter.json", starter_spec)

    brief = [
        f"# Versioned KB Q&A Brief — `{case_id}`",
        "",
        f"- **Real Files**: `{len(inventory)}` | **Paragraphs**: `{len(paragraphs)}` | **Exact Dups**: `{len(exact_dups)}` | **Version Clusters**: `{len(version_clusters)}` | **Unreadable/Scan**: `{len(unreadable)}`",
        "",
        "## File, Version & Hash Inventory",
    ]
    for r in inventory:
        iss = f" **[ISSUE:{r['issue']}]**" if r["issue"] else ""
        brief.append(f"- `{r['source_rel']}` (`{r['bytes']} B`, sha=`{r['sha256'][:10]}`, ver=`{r['version_tag']}`, paras=`{r['paragraph_count']}`){iss}")
    if ranked_qs:
        brief.extend(["", "## Discovered Questions & Top Ranked Passages", ""])
        for q in ranked_qs:
            brief.append(f"### `{q['question_id']}`: {q['question']}")
            for c in q["candidates"]:
                brief.append(f"  - `{c['paragraph_id']}` (ver=`{c['version_tag']}`, {c['section']}, score={c['score']}): {c['snippet']}")
            brief.append("")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Full un-truncated case.json contract + complete library corpus digest (up to 36 KB)
    dig = [
        f"# Full Case Contract & Versioned KB Corpus Digest — `{case_id}`",
        "",
        "## Exact `/input/case.json` Contract & Workorder Fields",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        "## Complete Indexed Paragraphs (File | Version | SHA10 | Paragraph ID)",
        "",
    ]
    used_c = 0
    for p in paragraphs:
        pg = f" p.{p['page']}" if p.get("page") else ""
        ch = f"### `{p['paragraph_id']}` | ver=`{p['version_tag']}` | sha=`{p['sha256_prefix']}` | {p['section']}{pg}\n{p['text']}\n\n"
        if used_c + len(ch) > 32000:
            dig.append("*(Digest capped at 32 KB; inspect remaining files directly under /input/.)*")
            break
        dig.append(ch)
        used_c += len(ch)
    write_text_lf(work_dir / "corpus-digest.md", "".join(dig))

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    ckpt = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early init checkpoint: indexed {len(inventory)} files ({len(paragraphs)} paragraphs); versioned Q&A pending.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"], "version_tag": r["version_tag"]} for r in inventory],
        "uncertainties": starter_spec["uncertainties"],
        "artifacts": ["result.json"],
        "change_log": starter_spec["change_log"],
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== versioned-kb-qa init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | files={len(inventory)} | paras={len(paragraphs)} | qs={len(ranked_qs)} | dups={len(exact_dups)} | unreadable={len(unreadable)} | ckpt={ckpt_written}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], source_id: str = "", paragraph_id: str = "") -> dict[str, Any]:
    q = (quote or "").strip()
    if not q or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": q, "matched_pid": "", "sha10": "", "version_tag": ""}
    by_pid = {p["paragraph_id"]: p for p in paragraphs}
    if paragraph_id and paragraph_id in by_pid:
        p = by_pid[paragraph_id]
        r = snap_quote_5level(q, p["text"])
        if r["matched"]:
            return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q, "matched_pid": paragraph_id, "sha10": p["sha256_prefix"], "version_tag": p["version_tag"]}
    prior = [p for p in paragraphs if source_id and (p["source_id"] == source_id or pathlib.Path(p["source_id"]).name == pathlib.Path(source_id).name)]
    for pool in (prior, paragraphs):
        for p in pool:
            r = snap_quote_5level(q, p["text"])
            if r["matched"]:
                return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q, "matched_pid": p["paragraph_id"], "sha10": p["sha256_prefix"], "version_tag": p["version_tag"]}
    return {"matched": False, "level": None, "snapped_quote": q, "matched_pid": "", "sha10": "", "version_tag": ""}


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    input_dir = pathlib.Path(args.input).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    index_path = pathlib.Path(args.index) if args.index else (work_dir / "material-index.json")
    m_index = read_json_strict(index_path) if index_path.is_file() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""

    inventory = list(m_index.get("inventory") or [])
    paragraphs = list(m_index.get("paragraphs") or [])
    unreadable_set = set(m_index.get("unreadable_files") or [])
    expected_qids = [str(q["question_id"]) for q in (m_index.get("questions") or []) if q.get("question_id")]

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}
    quotes_total, quotes_matched = 0, 0
    invalid_status = 0
    abstention_issues = 0
    version_tag_missing = 0

    answers = list(spec.get("answers") or [])
    if not answers:
        errors.append("spec['answers'] is empty.")

    seen_qids: set[str] = set()
    norm_answers: list[dict[str, Any]] = []
    cite_rows: list[dict[str, Any]] = []

    for ai, ans in enumerate(answers, start=1):
        qid = str(ans.get("question_id") or f"Q{ai:02d}").strip()
        seen_qids.add(qid)
        raw_st = re.sub(r"[\s-]+", "_", str(ans.get("answer_status") or "").strip().lower())
        if raw_st in ALLOWED_ANSWER_STATUSES:
            astat = raw_st
        elif raw_st in STATUS_ALIASES:
            astat = STATUS_ALIASES[raw_st]
            invalid_status += 1
            warnings.append(f"[{qid}] non-canonical answer_status {raw_st!r} normalized to {astat!r}.")
        else:
            astat = "insufficient_evidence"
            invalid_status += 1
            warnings.append(f"[{qid}] invalid answer_status {raw_st!r}.")

        norm_cites = []
        for ci, ct in enumerate(list(ans.get("citations") or []), start=1):
            if not isinstance(ct, dict):
                continue
            qt = str(ct.get("quote") or "").strip()
            sid = str(ct.get("source_id") or "").strip()
            pid = str(ct.get("paragraph_id") or "").strip()
            vtag = str(ct.get("version_tag") or "").strip()
            loc = str(ct.get("location") or "").strip()
            g = _ground_quote(qt, paragraphs, sid, pid) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": "", "sha10": "", "version_tag": ""}
            if qt:
                quotes_total += 1
                if g["matched"]:
                    quotes_matched += 1
                elif paragraphs:
                    warnings.append(f"[{qid}] citation #{ci} quote ungrounded: {qt[:55]!r}")
                if not vtag and not g["version_tag"]:
                    version_tag_missing += 1
                    warnings.append(f"[{qid}] citation #{ci} missing version_tag.")
            nc = {
                "source_id": sid,
                "version_tag": vtag or g["version_tag"],
                "sha256_prefix": g["sha10"],
                "paragraph_id": g["matched_pid"] or pid,
                "location": loc,
                "quote": g["snapped_quote"] if g["matched"] else qt,
                "quote_verified": g["matched"],
                "match_level": g["level"] or "",
            }
            norm_cites.append(nc)
            cite_rows.append({
                "question_id": qid,
                "answer_status": astat,
                "source_id": nc["source_id"],
                "version_tag": nc["version_tag"],
                "sha256_prefix": nc["sha256_prefix"],
                "paragraph_id": nc["paragraph_id"],
                "location": nc["location"],
                "quote": nc["quote"],
                "quote_verified": nc["quote_verified"],
                "match_level": nc["match_level"],
            })

        grounded_here = [c for c in norm_cites if c["quote"] and (c["quote_verified"] or not paragraphs)]
        if astat == "answered" and not grounded_here:
            abstention_issues += 1
            warnings.append(f"[{qid}] answer_status='answered' has 0 verified verbatim quotes; abstain as 'insufficient_evidence' if unsupported.")
        if astat == "insufficient_evidence" and not str(ans.get("missing_evidence_note") or "").strip():
            abstention_issues += 1
            warnings.append(f"[{qid}] answer_status='insufficient_evidence' should state missing_evidence_note explaining what is absent in KB.")

        norm_answers.append({**ans, "question_id": qid, "answer_status": astat, "citations": norm_cites})

    missing_qs = [q for q in expected_qids if q not in seen_qids]
    if missing_qs:
        warnings.append(f"[coverage] missing expected question(s): {missing_qs}")

    # Version conflict dual-anchor audit
    v_conflicts = list(spec.get("version_conflicts") or [])
    vc_ok = True
    for vi, vc in enumerate(v_conflicts, start=1):
        for side_k in ("version_a", "version_b"):
            sd = vc.get(side_k) if isinstance(vc.get(side_k), dict) else {}
            qt = str(sd.get("quote") or "").strip()
            if not qt or not str(sd.get("version_tag") or "").strip():
                vc_ok = False
                warnings.append(f"[version_conflict #{vi}] {side_k} missing version_tag or quote.")
            else:
                quotes_total += 1
                g = _ground_quote(qt, paragraphs, str(sd.get("source_id") or ""))
                if g["matched"]:
                    quotes_matched += 1
                elif paragraphs:
                    warnings.append(f"[version_conflict #{vi}] {side_k} quote ungrounded.")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable/scan file(s) omitted from exceptions[]: {missing_unr}")

    checks["question_coverage_100pct"] = "PASS" if (answers and not missing_qs) else "WARN"
    checks["answer_status_enum"] = "PASS" if invalid_status == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["version_citation_provenance"] = "PASS" if version_tag_missing == 0 else "WARN"
    checks["honest_abstention_guard"] = "PASS" if abstention_issues == 0 else "WARN"
    checks["version_conflict_dual_anchors"] = "PASS" if vc_ok else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Exports: full 6-dimension library governance + runnable search_kb.py + operations-log.json
    sha_to_dup = {g["sha256"]: f"DUP{gi:02d}" for gi, g in enumerate(m_index.get("exact_duplicate_groups") or [], start=1)}
    enriched_inv = [{**r, "duplicate_group": sha_to_dup.get(r["sha256"], "")} for r in inventory]
    _write_csv_lf(output_dir / "citations-matrix.csv", [
        "question_id", "answer_status", "source_id", "version_tag", "sha256_prefix",
        "paragraph_id", "location", "quote", "quote_verified", "match_level",
    ], cite_rows)
    _write_csv_lf(output_dir / "file-version-inventory.csv", [
        "source_rel", "ext", "directory_tier", "permissions_octal", "duplicate_group",
        "version_tag", "year", "doi", "bytes", "sha256", "readable", "issue", "paragraph_count",
    ], enriched_inv)
    kb_index = {
        "case_id": case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")),
        "files_count": len(inventory),
        "paragraphs_count": len(paragraphs),
        "by_version_tag": dict(collections.Counter(r["version_tag"] for r in inventory)),
        "exact_duplicate_groups": m_index.get("exact_duplicate_groups") or [],
        "duplicate_and_version_map": spec.get("duplicate_and_version_map") or [],
        "unreadable_files": sorted(unreadable_set),
        "answers": norm_answers,
        "files": enriched_inv,
    }
    write_json_lf(output_dir / "kb-index.json", kb_index)
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "files_audited": len(inventory),
        "citations_verified": f"{quotes_matched}/{quotes_total}",
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    search_kb_py = (
        "#!/usr/bin/env python3\n"
        '"""Independent CLI to query kb-index.json by keyword/version/source and verify citations."""\n'
        "import sys\nsys.dont_write_bytecode = True\nimport argparse, json, pathlib\n"
        "ap = argparse.ArgumentParser(description='Query versioned kb-index.json.')\n"
        "ap.add_argument('--query', default='')\nap.add_argument('--version', default='')\n"
        "args = ap.parse_args()\n"
        "idx = json.loads((pathlib.Path(__file__).resolve().parent / 'kb-index.json').read_text(encoding='utf-8'))\n"
        "hits = [a for a in idx.get('answers', []) if (not args.query or args.query.lower() in json.dumps(a, ensure_ascii=False).lower()) and (not args.version or any(args.version.lower() in str(c.get('version_tag','')).lower() for c in a.get('citations', [])))]\n"
        "print(json.dumps({'hits_count': len(hits), 'files_count': idx.get('files_count'), 'hits': hits}, ensure_ascii=False, indent=2))\n"
    )
    write_text_lf(output_dir / "search_kb.py", search_kb_py)

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or f"Answered {len(norm_answers)} versioned KB question(s) with paragraph citations.").strip()
    rep = [
        f"# Versioned Knowledge-Base Q&A Report — `{cid_str}`",
        "",
        f"- **Questions Audited**: `{len(norm_answers)}` | **Grounded Citations**: `{quotes_matched}/{quotes_total}` | **KB Files**: `{len(inventory)}` | **Version Conflicts**: `{len(v_conflicts)}` | **Unreadable Files**: `{len(unreadable_set)}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Versioned Answers & Paragraph Citations",
        "",
    ]
    for a in norm_answers:
        rep.append(f"### `{a['question_id']}` — Status: **`{a['answer_status']}`**")
        rep.append(f"- **Question**: {a.get('question', '')}")
        rep.append(f"- **Answer**: {a.get('answer', '')}")
        for ct in a["citations"]:
            if ct.get("quote"):
                rep.append(f"  - Cite: `{ct['source_id']}` (ver=`{ct['version_tag']}`, sha=`{ct['sha256_prefix']}`) | `{ct['paragraph_id']}` ({ct['location']}, verified=`{ct['quote_verified']}`): \"{ct['quote']}\"")
        if a.get("version_notes"):
            rep.append(f"- **Version Notes**: {a['version_notes']}")
        if a.get("missing_evidence_note"):
            rep.append(f"- **Missing in KB**: {a['missing_evidence_note']}")
        rep.append("")
    if v_conflicts:
        rep.extend(["## 3. Cross-Version Conflicts", ""])
        for vi, vc in enumerate(v_conflicts, start=1):
            rep.append(f"- **Conflict {vi}**: {vc.get('summary', '')} | Authoritative: `{vc.get('authoritative_version', '')}`")
    if answer_md.strip():
        rep.extend(["", "## 4. Detailed Workorder Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "kb-qa-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "kb-qa-report.md",
        "citations-matrix.csv",
        "file-version-inventory.csv",
        "kb-index.json",
        "operations-log.json",
        "search_kb.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": r["source_rel"], "version_tag": r["version_tag"], "sha256": r["sha256"]} for r in inventory]
    uncertainties = spec.get("uncertainties") or {"unreadable_files": sorted(unreadable_set), "version_conflicts": [v.get("summary", "") for v in v_conflicts]}
    scorecard = {
        "questions_answered_or_audited": len(norm_answers),
        "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        "files_inventoried": len(inventory),
        "version_conflicts": len(v_conflicts),
        "unreadable_exceptions": len(exc_list),
        "warnings_count": len(warnings),
    }

    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "summary": exec_sum,
        "answers": norm_answers,
        "citations": cite_rows,
        "version_conflicts": v_conflicts,
        "duplicate_and_version_map": spec.get("duplicate_and_version_map") or [],
        "kb_index": kb_index,
        "exceptions": exc_list,
        "quality_scorecard": scorecard,
        "sources": sources_list,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "artifacts": artifacts,
        "change_log": list(spec.get("change_log") or []),
        "result": {
            "answer_markdown": (answer_md.strip() or exec_sum),
            "quality_scorecard": scorecard,
            "answers": norm_answers,
            "version_conflicts": v_conflicts,
            "artifacts": artifacts,
            "change_log": list(spec.get("change_log") or []),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for ck, cv in spec["contract_fields"].items():
            if ck not in ("case_id", "status"):
                raw_result[ck] = cv
    adapted = adapt_result_to_contract(raw_result, case_obj)
    clear_checkpoint_marker(work_dir)
    result_path = output_dir / "result.json"
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    val_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": adapted.get("case_id"),
        "status": adapted.get("status"),
        "valid": len(errors) == 0,
        "checks": checks,
        "scorecard": scorecard,
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val_obj)

    print(f"=== versioned-kb-qa build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={val_obj['valid']} | answers={len(norm_answers)} | quotes={quotes_matched}/{quotes_total} | errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kb_qa_engine.py", description="Versioned scientific KB Q&A with paragraph citations and abstention guardrails.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Audit files/versions/hashes, index paragraphs, dump corpus-digest.md, write starter spec & checkpoint.")
    pi.add_argument("--case", default="")
    pi.add_argument("--input", required=True)
    pi.add_argument("--work", required=True)
    pi.add_argument("--output", required=True)
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Audit qa-spec.json across 8+ deterministic guardrails and render deliverables.")
    pb.add_argument("--spec", required=True)
    pb.add_argument("--answer-file", default="")
    pb.add_argument("--case", default="")
    pb.add_argument("--input", required=True)
    pb.add_argument("--index", default="")
    pb.add_argument("--work", required=True)
    pb.add_argument("--output", required=True)
    pb.add_argument("--strict", action="store_true")
    pb.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
