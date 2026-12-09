#!/usr/bin/env python3
"""Scientific Literature Screening, Dedup, Conflict Adjudication & Explainable Ranking Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
all-record literature screening, 3-axis taxonomy classification, deterministic weighted
scoring with explicit tie-breaking, duplicate/preprint consolidation, conflicting-opinion
adjudication, and independently verifiable back-linking:
  1. `init`: Audits `/input/` across CSV/TSV/JSON/JSONL/BibTeX/RIS/MD/TXT/XML/DOCX/PDF,
     registers 100% of candidate records (both structured export rows and standalone
     papers), detects exact/DOI/near-title duplicates, preprint-vs-published pairs,
     conflicting-opinion fixtures (e.g., search09), and missing abstracts/years; dumps
     full 32 KB `corpus-digest.md` + exact `case.json` contract, `case-brief.md`,
     `rank-spec.starter.json`, and early non-overwriting `partial` checkpoint.
  2. `build`: Enforces 10 deterministic guardrails (100% all-record screening coverage,
     3-axis decision/relevance/tier coherence, deterministic weighted score & tie-broken
     rank recomputation, duplicate/preprint resolution linkage, conflicting-opinion
     adjudication guard, 5-level lossless quote grounding, missing-metadata honesty,
     unnegated finite-snapshot overclaim guard blocking live DB / global recall /
     fabricated human review claims, runnable `verify_ranking.py` verifier CLI, and
     `contract_fields` merge + strict harness `output_contract`).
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

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}

ALLOWED_DECISIONS = ("include", "maybe", "exclude")
DECISION_ALIASES = {
    "include": "include",
    "included": "include",
    "keep": "include",
    "retain": "include",
    "保留": "include",
    "纳入": "include",
    "maybe": "maybe",
    "uncertain": "maybe",
    "borderline": "maybe",
    "review": "maybe",
    "escalate": "maybe",
    "待定": "maybe",
    "人工复核": "maybe",
    "exclude": "exclude",
    "excluded": "exclude",
    "drop": "exclude",
    "reject": "exclude",
    "排除": "exclude",
}
ALLOWED_RELEVANCE = ("direct", "indirect", "irrelevant")
RELEVANCE_ALIASES = {
    "direct": "direct",
    "directly_relevant": "direct",
    "high": "direct",
    "直接相关": "direct",
    "indirect": "indirect",
    "partially_relevant": "indirect",
    "medium": "indirect",
    "间接相关": "indirect",
    "irrelevant": "irrelevant",
    "not_relevant": "irrelevant",
    "unrelated": "irrelevant",
    "low": "irrelevant",
    "不相关": "irrelevant",
}
ALLOWED_TIERS = ("core_evidence", "method_reference", "background", "duplicate_superseded", "excluded_noise")
TIER_ALIASES = {
    "core_evidence": "core_evidence",
    "core": "core_evidence",
    "primary": "core_evidence",
    "核心证据": "core_evidence",
    "method_reference": "method_reference",
    "method": "method_reference",
    "methodology": "method_reference",
    "方法参考": "method_reference",
    "background": "background",
    "context": "background",
    "review": "background",
    "背景资料": "background",
    "duplicate_superseded": "duplicate_superseded",
    "duplicate": "duplicate_superseded",
    "superseded": "duplicate_superseded",
    "重复或旧版": "duplicate_superseded",
    "excluded_noise": "excluded_noise",
    "noise": "excluded_noise",
    "excluded": "excluded_noise",
    "排除噪声": "excluded_noise",
}
ALLOWED_CONFIDENCE = ("high", "medium", "low")

DECISION_PRIORITY = {"include": 3, "maybe": 2, "exclude": 1}
RELEVANCE_PRIORITY = {"direct": 3, "indirect": 2, "irrelevant": 1}

DEFAULT_WEIGHTS = {
    "rq_match": 0.35,
    "method_population_fit": 0.25,
    "evidence_quality": 0.25,
    "recency_scope_fit": 0.15,
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "is",
    "what", "which", "where", "when", "does", "have", "has", "into", "than", "also",
    "only", "using", "based", "study", "paper", "analysis",
}
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
PREPRINT_RE = re.compile(r"\b(arxiv|biorxiv|medrxiv|chemrxiv|ssrn|preprint|预印本|working paper)\b", re.I)
CONFLICT_RE = re.compile(r"\b(conflict|disagree|reviewer[_\s-]?[a-z0-9]|opinion|adjudicat|split\s+vote|search09|fixture|分歧|冲突|意见不一)\b", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+(?:database|pubmed|scopus|web\s+of\s+science|openalex|semantic\s+scholar)\s+(?:search|query|access|api)\b"
    r"|\bglobal\s+(?:recall|completeness|literature\s+coverage)\s+(?:achieved|verified|guaranteed|100%)\b"
    r"|\b(?:two|three|multiple)\s+independent\s+human\s+reviewers?\s+(?:screened|confirmed|verified|adjudicated)\b"
    r"|已接入实时数据库|实现全网文献100%召回|由两名独立人工评审完成双盲复核"
    r")",
    re.I,
)
NEGATION_PREFIX_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|unclaimed|avoid|refuse)\b|不宣称|并未|未接入|不声称|并非|绝不|无实时|不做",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = (text[max(0, m.start() - 60): m.start()] or "")
        # Only inspect negation within the same clause/sentence
        clause = re.split(r"[.!?\n。！？;；]", ctx)[-1]
        if NEGATION_PREFIX_RE.search(clause):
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


def _tokenize(text: str) -> list[str]:
    en = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{1,}", text) if w.lower() not in STOPWORDS]
    zh = re.findall(r"[\u4e00-\u9fff]{2,4}", text)
    return en + zh + extract_numeric_tokens(text)


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


def _extract_year(text: str) -> int | None:
    ys = [int(m.group(1)) for m in YEAR_RE.finditer(text or "")]
    return max(ys) if ys else None


def _extract_doi(text: str) -> str:
    m = DOI_RE.search(text or "")
    return m.group(1).rstrip(".,;)") if m else ""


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
            chunks: list[str] = []
            paras: list[dict[str, Any]] = []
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
    if ext in {".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".bib", ".ris", ".xml", ".yaml", ".yml", ".html"}:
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


def _pick_field(d: dict[str, Any], keys: tuple[str, ...]) -> str:
    lower_map = {str(k).strip().lower(): v for k, v in d.items()}
    for k in keys:
        if k in lower_map and lower_map[k] not in (None, ""):
            v = lower_map[k]
            if isinstance(v, list):
                return "; ".join(str(x) for x in v)
            return str(v).strip()
    return ""


def _is_candidate_dict(d: dict[str, Any]) -> bool:
    keys = {str(k).strip().lower() for k in d.keys()}
    has_title = bool(keys & {"title", "paper_title", "article_title", "headline", "标题", "篇名"})
    has_meta = bool(keys & {"abstract", "authors", "author", "doi", "year", "venue", "journal", "record_id", "paper_id", "pmid", "arxiv_id", "citation_key", "摘要", "作者"})
    return has_title or (has_meta and len(keys) >= 2)


def _extract_bibtex_records(txt: str, rel: str) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    entries = re.split(r"(?=@[A-Za-z]+\s*\{)", txt)
    for idx, ent in enumerate(entries, start=1):
        m = re.match(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,", ent.strip())
        if not m:
            continue
        etype, ckey = m.group(1).lower(), m.group(2).strip()
        fields: dict[str, str] = {}
        for fm in re.finditer(r"([A-Za-z0-9_-]+)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d+))", ent):
            val = (fm.group(2) or fm.group(3) or fm.group(4) or "").strip()
            fields[fm.group(1).lower()] = re.sub(r"\s+", " ", val)
        title = fields.get("title", "")
        if not title:
            continue
        recs.append({
            "raw_id": ckey or f"BIB-{idx:02d}",
            "title": title,
            "authors": fields.get("author", ""),
            "year": _extract_year(fields.get("year", "")),
            "doi": _extract_doi(fields.get("doi", "") or fields.get("url", "")),
            "venue": fields.get("journal", "") or fields.get("booktitle", "") or etype,
            "abstract": fields.get("abstract", ""),
            "notes": fields.get("note", "") or fields.get("annote", ""),
            "source_file": rel,
            "raw_locator": f"bibtex:{ckey}",
            "raw_fields": fields,
        })
    return recs


def _extract_structured_records(path: pathlib.Path, rel: str, txt: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    recs: list[dict[str, Any]] = []
    if ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        try:
            reader = csv.DictReader(io.StringIO(txt), delimiter=delim)
            for idx, row in enumerate(reader, start=1):
                if not isinstance(row, dict) or not _is_candidate_dict(row):
                    continue
                rid = _pick_field(row, ("record_id", "paper_id", "doc_id", "id", "pmid", "citation_key", "key", "编号")) or f"{path.stem}-R{idx:02d}"
                title = _pick_field(row, ("title", "paper_title", "article_title", "headline", "标题", "篇名"))
                abstract = _pick_field(row, ("abstract", "summary", "snippet", "text", "摘要"))
                authors = _pick_field(row, ("authors", "author", "creators", "作者"))
                year_s = _pick_field(row, ("year", "pub_year", "publication_year", "date", "年份"))
                doi = _extract_doi(_pick_field(row, ("doi", "url", "identifier", "link")) or abstract)
                venue = _pick_field(row, ("venue", "journal", "source", "conference", "publication", "期刊"))
                notes = _pick_field(row, ("notes", "note", "reviewer_a", "reviewer_b", "opinion", "opinions", "conflict", "comment", "comments", "label", "status", "备注"))
                extra_opinions = {k: str(v).strip() for k, v in row.items() if k and re.search(r"review|opinion|annot|label|decision|vote|conflict|fixture|dup", str(k), re.I) and str(v).strip()}
                recs.append({
                    "raw_id": rid,
                    "title": title or f"Untitled Row {idx} ({rel})",
                    "authors": authors,
                    "year": _extract_year(year_s),
                    "doi": doi,
                    "venue": venue,
                    "abstract": abstract,
                    "notes": notes,
                    "opinion_fields": extra_opinions,
                    "source_file": rel,
                    "raw_locator": f"row:{idx}",
                    "raw_fields": {k: str(v)[:300] for k, v in row.items() if k},
                })
        except Exception:
            pass
    elif ext in {".json", ".jsonl"}:
        items: list[dict[str, Any]] = []
        if ext == ".jsonl":
            for ln in txt.splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    obj = json.loads(ln)
                    if isinstance(obj, dict) and _is_candidate_dict(obj):
                        items.append(obj)
                except Exception:
                    continue
        else:
            try:
                obj = json.loads(txt)
                if isinstance(obj, list):
                    items = [x for x in obj if isinstance(x, dict) and _is_candidate_dict(x)]
                elif isinstance(obj, dict):
                    for k in ("records", "candidates", "papers", "documents", "results", "items", "articles", "entries", "hits"):
                        if isinstance(obj.get(k), list):
                            cand = [x for x in obj[k] if isinstance(x, dict) and _is_candidate_dict(x)]
                            if cand:
                                items.extend(cand)
            except Exception:
                pass
        for idx, row in enumerate(items, start=1):
            rid = _pick_field(row, ("record_id", "paper_id", "doc_id", "id", "pmid", "citation_key", "key")) or f"{path.stem}-J{idx:02d}"
            title = _pick_field(row, ("title", "paper_title", "article_title", "headline", "标题"))
            abstract = _pick_field(row, ("abstract", "summary", "snippet", "text", "摘要"))
            authors = _pick_field(row, ("authors", "author", "creators", "作者"))
            year_s = _pick_field(row, ("year", "pub_year", "publication_year", "date", "年份"))
            doi = _extract_doi(_pick_field(row, ("doi", "url", "identifier", "link")) or abstract)
            venue = _pick_field(row, ("venue", "journal", "source", "conference", "publication"))
            notes = _pick_field(row, ("notes", "note", "opinion", "opinions", "conflict", "comment", "comments", "label"))
            extra_opinions = {k: str(v)[:200] for k, v in row.items() if re.search(r"review|opinion|annot|label|decision|vote|conflict|fixture|dup", str(k), re.I) and v not in (None, "")}
            recs.append({
                "raw_id": rid,
                "title": title or f"Untitled Record {idx} ({rel})",
                "authors": authors,
                "year": _extract_year(year_s),
                "doi": doi,
                "venue": venue,
                "abstract": abstract,
                "notes": notes,
                "opinion_fields": extra_opinions,
                "source_file": rel,
                "raw_locator": f"json[{idx - 1}]",
                "raw_fields": {k: str(v)[:300] for k, v in row.items()},
            })
    elif ext == ".bib":
        recs.extend(_extract_bibtex_records(txt, rel))
    return recs


def _detect_duplicates_and_conflicts(records: list[dict[str, Any]], all_files_text: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    dup_clusters: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    # 1) DOI match
    by_doi: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for r in records:
        if r.get("doi"):
            by_doi[r["doi"].lower()].append(r)
    for doi, grp in by_doi.items():
        if len(grp) > 1:
            ids = [x["record_id"] for x in grp]
            dup_clusters.append({
                "cluster_id": f"DUP-DOI-{len(dup_clusters) + 1:02d}",
                "match_basis": f"exact_doi:{doi}",
                "record_ids": ids,
                "contains_preprint": any(x.get("is_preprint") for x in grp),
                "contains_fixture": any(x.get("is_fixture_hint") for x in grp),
            })
            for i in range(len(ids)):
                for j in range(i + 1, len(ids)):
                    seen_pairs.add((min(ids[i], ids[j]), max(ids[i], ids[j])))

    # 2) Normalized title similarity >= 0.88
    for i in range(len(records)):
        ni = _norm_title(records[i]["title"])
        if len(ni) < 12:
            continue
        for j in range(i + 1, len(records)):
            pair = (min(records[i]["record_id"], records[j]["record_id"]), max(records[i]["record_id"], records[j]["record_id"]))
            if pair in seen_pairs:
                continue
            nj = _norm_title(records[j]["title"])
            if len(nj) < 12:
                continue
            sim = 1.0 if ni == nj else difflib.SequenceMatcher(None, ni, nj).ratio()
            if sim >= 0.88:
                seen_pairs.add(pair)
                dup_clusters.append({
                    "cluster_id": f"DUP-TITLE-{len(dup_clusters) + 1:02d}",
                    "match_basis": f"title_similarity:{sim:.3f}",
                    "record_ids": [records[i]["record_id"], records[j]["record_id"]],
                    "contains_preprint": bool(records[i].get("is_preprint") or records[j].get("is_preprint")),
                    "contains_fixture": bool(records[i].get("is_fixture_hint") or records[j].get("is_fixture_hint")),
                })

    # 3) Conflicting opinions / search09 fixtures
    conflict_hints: list[dict[str, Any]] = []
    for r in records:
        blob = " ".join([
            r.get("title", ""), r.get("notes", ""), r.get("source_file", ""),
            json.dumps(r.get("opinion_fields") or {}, ensure_ascii=False),
        ])
        if r.get("opinion_fields") or CONFLICT_RE.search(blob):
            conflict_hints.append({
                "record_id": r["record_id"],
                "source_file": r["source_file"],
                "hint_type": "record_opinion_or_fixture",
                "detail": (json.dumps(r.get("opinion_fields") or {}, ensure_ascii=False) if r.get("opinion_fields") else r.get("notes", "")[:200]),
            })
    for rel, txt in all_files_text.items():
        if CONFLICT_RE.search(rel) or CONFLICT_RE.search(txt[:4000]):
            if not any(c["source_file"] == rel for c in conflict_hints):
                conflict_hints.append({
                    "record_id": "",
                    "source_file": rel,
                    "hint_type": "file_conflict_or_fixture",
                    "detail": rel,
                })
    return dup_clusters, conflict_hints


def _heuristic_score(record: dict[str, Any], query_tokens: set[str]) -> float:
    if not query_tokens:
        return 0.5
    toks = set(_tokenize(f"{record.get('title', '')} {record.get('abstract', '')} {record.get('venue', '')}"))
    overlap = len(query_tokens & toks)
    cov = overlap / max(1, min(len(query_tokens), 18))
    return round(min(1.0, 0.25 + 0.75 * cov), 4)


def _discover_research_question(case_obj: dict[str, Any], task_md: str) -> str:
    for k in ("research_question", "question", "query", "prompt", "task_description", "topic", "description", "goal"):
        v = case_obj.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, list) and v:
            return " | ".join(str(x) for x in v[:4])
    if task_md.strip():
        return task_md.strip()[:800]
    return "Screen and rank all candidate literature records against the case criteria."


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
    rq_text = _discover_research_question(case_obj, task_md)
    q_tokens = set(_tokenize(rq_text))

    inventory: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    all_files_text: dict[str, str] = {}
    records: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    def _unique_id(cand: str) -> str:
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", (cand or "REC").strip())[:48] or "REC"
        uid = base
        k = 2
        while uid in used_ids:
            uid = f"{base}_{k}"
            k += 1
        used_ids.add(uid)
        return uid

    all_paths = sorted(p for p in input_dir.rglob("*") if p.is_file())
    for p in all_paths:
        rel = _safe_rel(p, input_dir)
        if p.name.lower() in SKIP_META:
            continue
        sha = sha256_file(p)
        txt, paras, readable, issue = _extract_file_text(p, rel)
        inventory.append({
            "source_rel": rel,
            "ext": p.suffix.lower(),
            "bytes": p.stat().st_size,
            "sha256": sha,
            "readable": readable,
            "issue": issue,
            "paragraph_count": len(paras),
        })
        if not readable:
            continue
        all_files_text[rel] = txt
        paragraphs.extend(paras)

        # Try structured candidate extraction first (CSV/TSV/JSON/JSONL/BibTeX)
        s_recs = _extract_structured_records(p, rel, txt)
        if s_recs:
            for sr in s_recs:
                rid = _unique_id(sr["raw_id"])
                title = sr["title"]
                abstract = sr["abstract"]
                blob = f"{rel} {title} {sr.get('venue', '')} {abstract} {sr.get('notes', '')}"
                is_pre = bool(PREPRINT_RE.search(blob))
                is_fix = bool(re.search(r"search09|fixture|synthetic|duplicate[_-]?export|conflict", blob, re.I))
                rec = {
                    "record_id": rid,
                    "title": title,
                    "authors": sr["authors"],
                    "year": sr["year"],
                    "doi": sr["doi"],
                    "venue": sr["venue"],
                    "abstract": abstract[:1800],
                    "has_missing_abstract": len(abstract.strip()) < 25,
                    "has_missing_year": sr["year"] is None,
                    "is_preprint": is_pre,
                    "is_fixture_hint": is_fix,
                    "notes": sr.get("notes", ""),
                    "opinion_fields": sr.get("opinion_fields") or {},
                    "source_file": rel,
                    "raw_locator": sr["raw_locator"],
                    "sha256_prefix": sha[:10],
                }
                rec["heuristic_score"] = _heuristic_score(rec, q_tokens)
                records.append(rec)
                # Also index record abstract/title as verifiable paragraph for 5-level quote grounding
                para_text = f"Title: {title}\nAuthors: {sr['authors']}\nVenue: {sr['venue']} ({sr['year']})\nAbstract: {abstract}\nNotes: {sr.get('notes', '')}".strip()
                paragraphs.append({
                    "paragraph_id": f"{rid}#REC",
                    "source_id": rid,
                    "section": f"Record:{sr['raw_locator']}",
                    "page": None,
                    "text": para_text[:2600],
                })
        else:
            # Standalone paper or text document (PDF/DOCX/MD/TXT) — check if it is a paper vs query/criteria doc
            is_query_doc = bool(re.search(r"(?:^|/)(?:query|queries|criteria|rubric|workorder|protocol|instructions|search_?spec|conflict|opinions)", rel, re.I))
            if not is_query_doc and p.suffix.lower() in {".pdf", ".docx", ".md", ".txt"}:
                lines = [ln.strip() for ln in txt.splitlines() if ln.strip() and not ln.strip().startswith("[Page")]
                first_title = (lines[0].lstrip("#").strip() if lines else p.stem)[:180]
                rid = _unique_id(p.stem)
                yr = _extract_year(rel + " " + txt[:1500])
                doi = _extract_doi(txt[:4000])
                abstract_excerpt = re.sub(r"\s+", " ", txt[:1600]).strip()
                blob = f"{rel} {first_title} {abstract_excerpt}"
                rec = {
                    "record_id": rid,
                    "title": first_title,
                    "authors": "",
                    "year": yr,
                    "doi": doi,
                    "venue": "",
                    "abstract": abstract_excerpt,
                    "has_missing_abstract": len(abstract_excerpt) < 40,
                    "has_missing_year": yr is None,
                    "is_preprint": bool(PREPRINT_RE.search(blob)),
                    "is_fixture_hint": bool(re.search(r"search09|fixture|synthetic|conflict", blob, re.I)),
                    "notes": "",
                    "opinion_fields": {},
                    "source_file": rel,
                    "raw_locator": "full_document",
                    "sha256_prefix": sha[:10],
                }
                rec["heuristic_score"] = _heuristic_score(rec, q_tokens)
                records.append(rec)

    # Also inspect case.json itself if it embeds a candidate list directly
    for ck in ("candidates", "records", "papers", "documents", "search_results"):
        if isinstance(case_obj.get(ck), list):
            for idx, item in enumerate(case_obj[ck], start=1):
                if not isinstance(item, dict) or not _is_candidate_dict(item):
                    continue
                raw_id = _pick_field(item, ("record_id", "paper_id", "id", "key")) or f"CASE-R{idx:02d}"
                if raw_id in used_ids:
                    continue
                rid = _unique_id(raw_id)
                title = _pick_field(item, ("title", "paper_title", "article_title")) or f"Case Record {idx}"
                abstract = _pick_field(item, ("abstract", "summary", "snippet", "text"))
                yr = _extract_year(_pick_field(item, ("year", "pub_year", "date")))
                doi = _extract_doi(_pick_field(item, ("doi", "url")) or abstract)
                rec = {
                    "record_id": rid,
                    "title": title,
                    "authors": _pick_field(item, ("authors", "author")),
                    "year": yr,
                    "doi": doi,
                    "venue": _pick_field(item, ("venue", "journal", "source")),
                    "abstract": abstract[:1800],
                    "has_missing_abstract": len(abstract.strip()) < 25,
                    "has_missing_year": yr is None,
                    "is_preprint": bool(PREPRINT_RE.search(f"{title} {abstract}")),
                    "is_fixture_hint": bool(re.search(r"search09|fixture|synthetic|conflict", json.dumps(item, ensure_ascii=False), re.I)),
                    "notes": _pick_field(item, ("notes", "opinion", "conflict")),
                    "opinion_fields": {k: str(v)[:200] for k, v in item.items() if re.search(r"review|opinion|conflict|label", str(k), re.I)},
                    "source_file": "case.json",
                    "raw_locator": f"case.json:{ck}[{idx - 1}]",
                    "sha256_prefix": "",
                }
                rec["heuristic_score"] = _heuristic_score(rec, q_tokens)
                records.append(rec)
                paragraphs.append({
                    "paragraph_id": f"{rid}#REC",
                    "source_id": rid,
                    "section": f"case.json:{ck}[{idx - 1}]",
                    "page": None,
                    "text": f"Title: {title}\nAbstract: {abstract}",
                })

    dup_clusters, conflict_hints = _detect_duplicates_and_conflicts(records, all_files_text)
    unreadable_files = [r for r in inventory if not r["readable"]]

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "research_question": rq_text,
        "files_count": len(inventory),
        "records_count": len(records),
        "paragraphs_count": len(paragraphs),
        "inventory": inventory,
        "records": records,
        "duplicate_clusters": dup_clusters,
        "conflict_hints": conflict_hints,
        "unreadable_files": unreadable_files,
        "paragraphs": paragraphs,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # 32 KB sweet-spot corpus-digest.md (exact case.json contract + task.md + all records + aux docs)
    digest: list[str] = [
        f"# Literature Screening & Ranking Corpus Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract & Inputs",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        f"## Inventory Summary ({len(inventory)} files, {len(records)} candidate records, {len(dup_clusters)} duplicate/preprint clusters, {len(conflict_hints)} conflict/fixture hints)",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2600], ""])
    if dup_clusters:
        digest.append("## Auto-Detected Duplicate / Preprint Clusters")
        for dc in dup_clusters:
            digest.append(f"- `{dc['cluster_id']}` ({dc['match_basis']}): `{dc['record_ids']}` | preprint=`{dc['contains_preprint']}` | fixture=`{dc['contains_fixture']}`")
        digest.append("")
    if conflict_hints:
        digest.append("## Auto-Detected Conflicting Opinions / Fixture Hints")
        for ch in conflict_hints[:15]:
            digest.append(f"- `{ch['record_id'] or ch['source_file']}` ({ch['hint_type']}): {ch['detail']}")
        digest.append("")
    digest.append("## All Candidate Records")
    budget_chars = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    for r in records:
        blk = (
            f"### `{r['record_id']}` — {r['title']}\n"
            f"- Source: `{r['source_file']}` ({r['raw_locator']}) | Year: `{r['year']}` | DOI: `{r['doi']}` | Venue: `{r['venue']}` | Preprint: `{r['is_preprint']}` | FixtureHint: `{r['is_fixture_hint']}`\n"
            f"- Missing Abstract: `{r['has_missing_abstract']}` | Missing Year: `{r['has_missing_year']}` | Heuristic Score: `{r['heuristic_score']}`\n"
        )
        if r.get("opinion_fields"):
            blk += f"- Opinion/Conflict Fields: `{json.dumps(r['opinion_fields'], ensure_ascii=False)}`\n"
        if r.get("abstract"):
            blk += f"- Abstract/Excerpt: {r['abstract'][:600]}\n"
        if cur_len + len(blk) > budget_chars - 3000:
            blk = blk[:420] + "... [truncated to 32KB budget]\n"
        digest.append(blk)
        cur_len += len(blk)
    # Include query/criteria/conflict auxiliary files in remaining budget
    for rel, txt in all_files_text.items():
        if cur_len >= budget_chars:
            break
        if re.search(r"query|criteria|rubric|conflict|opinion|search09|workorder|protocol|readme|note", rel, re.I):
            rem = max(0, budget_chars - cur_len)
            if rem > 200:
                sec = f"## Auxiliary File: `{rel}`\n```\n{txt[:min(3000, rem)]}\n```\n"
                digest.append(sec)
                cur_len += len(sec)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    # Concise case-brief.md
    brief = [
        f"# Screening Brief — `{m_index['case_id']}`",
        "",
        f"- **Research Question**: {rq_text[:400]}",
        f"- **Candidate Records**: `{len(records)}` (100% MUST be screened; 0 dropped)",
        f"- **Duplicate/Preprint Clusters**: `{len(dup_clusters)}` | **Conflict/Fixture Hints**: `{len(conflict_hints)}` | **Unreadable Files**: `{len(unreadable_files)}`",
        "",
        "| Rank(Heur) | record_id | year | preprint | missing_abs | title |",
        "|---:|---|---:|---|---|---|",
    ]
    for hi, r in enumerate(sorted(records, key=lambda x: (-x["heuristic_score"], x["record_id"])), start=1):
        brief.append(f"| {hi} | `{r['record_id']}` | {r['year'] or 'MISSING'} | {r['is_preprint']} | {r['has_missing_abstract']} | {r['title'][:90]} |")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Starter spec with 100% records pre-populated
    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "research_question": rq_text,
        "scope_boundary": "Finite local snapshot only; no live database querying, global literature recall, or fabricated human review is claimed.",
        "inclusion_criteria": [
            "IC1: Directly addresses the target research question, population/system, and outcome.",
            "IC2: Provides verifiable empirical, methodological, or authoritative synthesis evidence within scope.",
        ],
        "exclusion_criteria": [
            "EC1: Off-topic subject/population/design despite superficial keyword overlap.",
            "EC2: Superseded preprint or duplicate export record already represented by a canonical published version.",
        ],
        "scoring_weights": dict(DEFAULT_WEIGHTS),
        "tie_break_rule": "decision_priority (include>maybe>exclude) -> computed_score desc -> relevance_priority (direct>indirect>irrelevant) -> complete_metadata -> publication_year desc -> record_id asc",
        "executive_summary": "",
        "screened_records": [
            {
                "record_id": r["record_id"],
                "title": r["title"],
                "authors": r["authors"],
                "year": r["year"],
                "doi": r["doi"],
                "venue": r["venue"],
                "source_file": r["source_file"],
                "decision": "maybe",
                "relevance": "indirect",
                "tier": "background",
                "criteria_scores": {
                    "rq_match": r["heuristic_score"],
                    "method_population_fit": 0.5,
                    "evidence_quality": 0.5,
                    "recency_scope_fit": 0.5,
                },
                "criteria_hit": [],
                "criteria_missed": [],
                "duplicate_of": "",
                "is_preprint": r["is_preprint"],
                "is_synthetic_fixture": r["is_fixture_hint"],
                "confidence": "low" if r["has_missing_abstract"] else "medium",
                "evidence_quote": "",
                "rationale": "",
                "metadata_gaps": (["missing_abstract"] if r["has_missing_abstract"] else []) + (["missing_year"] if r["has_missing_year"] else []),
            }
            for r in records
        ],
        "duplicate_resolutions": [
            {
                "cluster_id": dc["cluster_id"],
                "canonical_record_id": dc["record_ids"][0],
                "superseded_record_ids": dc["record_ids"][1:],
                "match_basis": dc["match_basis"],
                "resolution_rule": "Retain canonical published record; mark duplicate/preprint/synthetic export as duplicate_superseded.",
            }
            for dc in dup_clusters
        ],
        "conflict_adjudications": [
            {
                "conflict_id": f"CONF-{ci:02d}",
                "record_id": ch["record_id"] or ch["source_file"],
                "source_fixture": ch["source_file"],
                "conflicting_opinions": ch["detail"],
                "adjudication_rule": "Apply explicit IC/EC rules against actual record text; escalate ambiguous cases to maybe/human review without claiming completed human review.",
                "final_decision": "maybe",
                "is_input_fixture": True,
                "rationale": "",
            }
            for ci, ch in enumerate(conflict_hints, start=1)
        ],
        "exceptions": [
            {"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."}
            for u in unreadable_files
        ],
        "uncertainties": [
            "Finite snapshot only; results reflect only the provided input files and do not claim live database recall or completed human double-blind screening."
        ],
        "change_log": [
            "Initialized 100% candidate record inventory, duplicate/preprint cluster scan, and conflict fixture check."
        ],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "rank-spec.starter.json", starter)

    # Early non-overwriting partial checkpoint
    ckpt_payload = adapt_result_to_contract({
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "status": "partial",
        "executive_summary": f"Indexed {len(records)} candidate records across {len(inventory)} files ({len(dup_clusters)} duplicate clusters, {len(conflict_hints)} conflict hints). Awaiting domain screening & ranking build.",
        "screened_records": [],
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; screening and ranking not yet finalized."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)
    print(f"INIT OK | case_id={m_index['case_id']} | files={len(inventory)} | records={len(records)} | dups={len(dup_clusters)} | conflicts={len(conflict_hints)} | unreadable={len(unreadable_files)}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], record_id: str, source_file: str) -> dict[str, Any]:
    if not quote or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": ""}
    preferred = [p for p in paragraphs if p.get("source_id") in {record_id, source_file}]
    others = [p for p in paragraphs if p.get("source_id") not in {record_id, source_file}]
    for pool in (preferred, others):
        for p in pool:
            res = snap_quote_5level(quote, p.get("text", ""))
            if res["matched"]:
                return {"matched": True, "level": res["level"], "snapped_quote": res["snapped_quote"], "matched_pid": p.get("paragraph_id", "")}
    return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": ""}


def _emit_verify_ranking_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Standalone deterministic verifier for literature screening & ranking outputs.

Usage:
  python3 verify_ranking.py [--data ranked-screening.json] [--top-k 5]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib

DECISION_PRIORITY = {"include": 3, "maybe": 2, "exclude": 1}
RELEVANCE_PRIORITY = {"direct": 3, "indirect": 2, "irrelevant": 1}


def main() -> int:
    ap = argparse.ArgumentParser(description="Independently verify weighted scores, tie-breaking, coverage, and dedup.")
    ap.add_argument("--data", default=str(pathlib.Path(__file__).resolve().parent / "ranked-screening.json"))
    ap.add_argument("--top-k", type=int, default=5)
    args = ap.parse_args()
    data = json.loads(pathlib.Path(args.data).read_text(encoding="utf-8"))
    weights = data.get("normalized_weights") or data.get("scoring_weights") or {}
    records = data.get("records") or []
    errors = []

    recomputed = []
    for r in records:
        cs = r.get("criteria_scores") or {}
        score = round(sum(float(weights.get(k, 0.0)) * float(cs.get(k, 0.0)) for k in weights), 4)
        if abs(score - float(r.get("computed_score", 0.0))) > 0.002:
            errors.append(f"Score mismatch on {r['record_id']}: expected {score}, got {r.get('computed_score')}")
        recomputed.append((r, score))

    def _sort_key(item):
        r, score = item
        dec_p = DECISION_PRIORITY.get(r.get("decision", "exclude"), 0)
        rel_p = RELEVANCE_PRIORITY.get(r.get("relevance", "irrelevant"), 0)
        complete = 0 if (r.get("metadata_gaps") or []) else 1
        yr = int(r["year"]) if str(r.get("year") or "").isdigit() else 0
        dup_pen = 0 if r.get("tier") == "duplicate_superseded" else 1
        return (-dec_p, -dup_pen, -score, -rel_p, -complete, -yr, str(r.get("record_id", "")))

    ordered = sorted(recomputed, key=_sort_key)
    for rank, (r, score) in enumerate(ordered, start=1):
        if int(r.get("computed_rank", -1)) != rank:
            errors.append(f"Rank mismatch on {r['record_id']}: expected {rank}, got {r.get('computed_rank')}")

    top_k = ordered[: args.top_k]
    dups_in_topk = [r["record_id"] for r, _ in top_k if r.get("tier") == "duplicate_superseded"]
    if dups_in_topk:
        errors.append(f"Superseded duplicate leaked into Top-{args.top_k}: {dups_in_topk}")

    print(f"VERIFY_RANKING | records={len(records)} | top_k={len(top_k)} | errors={len(errors)}")
    for rank, (r, score) in enumerate(top_k, start=1):
        print(f"  #{rank} [{r['decision']}/{r['relevance']}/{r['tier']}] score={score:.4f} | {r['record_id']} | {r['title'][:75]}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_ranking.py", script)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_obj = read_json_strict(pathlib.Path(args.case)) if pathlib.Path(args.case).exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    answer_md = ""
    if args.answer_file and pathlib.Path(args.answer_file).exists():
        answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace")

    idx_records = {r["record_id"]: r for r in (m_index.get("records") or [])}
    paragraphs = m_index.get("paragraphs") or []
    dup_clusters = m_index.get("duplicate_clusters") or []
    conflict_hints = m_index.get("conflict_hints") or []
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}

    # Normalize weights deterministically
    raw_weights = spec.get("scoring_weights") or dict(DEFAULT_WEIGHTS)
    clean_weights: dict[str, float] = {}
    for k, v in raw_weights.items():
        try:
            fv = float(v)
            if fv >= 0:
                clean_weights[str(k)] = fv
        except Exception:
            continue
    if not clean_weights:
        clean_weights = dict(DEFAULT_WEIGHTS)
    w_sum = sum(clean_weights.values()) or 1.0
    norm_weights = {k: round(v / w_sum, 6) for k, v in clean_weights.items()}

    warnings: list[str] = []
    checks: dict[str, str] = {}

    taxonomy_issues = 0
    score_drift_issues = 0
    quotes_total = 0
    quotes_matched = 0
    missing_meta_issues = 0
    rationale_issues = 0

    raw_screened = list(spec.get("screened_records") or [])
    seen_rids: set[str] = set()
    norm_records: list[dict[str, Any]] = []

    for rec in raw_screened:
        if not isinstance(rec, dict):
            continue
        rid = str(rec.get("record_id") or "").strip()
        if not rid:
            warnings.append("[record] missing record_id in screened_records[]")
            continue
        seen_rids.add(rid)
        meta = idx_records.get(rid) or {}

        raw_dec = str(rec.get("decision") or "").strip().lower()
        dec = DECISION_ALIASES.get(raw_dec)
        if dec not in ALLOWED_DECISIONS:
            taxonomy_issues += 1
            warnings.append(f"[{rid}] invalid decision={raw_dec!r}; expected one of {ALLOWED_DECISIONS}")
            dec = "maybe"

        raw_rel = str(rec.get("relevance") or "").strip().lower()
        rel_lbl = RELEVANCE_ALIASES.get(raw_rel)
        if rel_lbl not in ALLOWED_RELEVANCE:
            taxonomy_issues += 1
            warnings.append(f"[{rid}] invalid relevance={raw_rel!r}; expected one of {ALLOWED_RELEVANCE}")
            rel_lbl = "indirect"

        raw_tier = str(rec.get("tier") or "").strip().lower()
        tier = TIER_ALIASES.get(raw_tier)
        if tier not in ALLOWED_TIERS:
            taxonomy_issues += 1
            warnings.append(f"[{rid}] invalid tier={raw_tier!r}; expected one of {ALLOWED_TIERS}")
            tier = "background"

        # Coherence rules across the 3 axes
        if dec == "include" and (rel_lbl == "irrelevant" or tier in {"excluded_noise", "duplicate_superseded"}):
            taxonomy_issues += 1
            warnings.append(f"[{rid}] incoherent 3-axis labels: decision={dec}, relevance={rel_lbl}, tier={tier}")
        if dec == "exclude" and tier == "core_evidence":
            taxonomy_issues += 1
            warnings.append(f"[{rid}] incoherent 3-axis labels: decision='exclude' cannot have tier='core_evidence'")
        if rec.get("duplicate_of") and dec == "include":
            taxonomy_issues += 1
            warnings.append(f"[{rid}] duplicate_of={rec.get('duplicate_of')!r} should not be decision='include' (double-counting risk)")

        # Recompute deterministic weighted score
        c_scores_raw = rec.get("criteria_scores") or {}
        c_scores: dict[str, float] = {}
        for k in norm_weights:
            try:
                val = float(c_scores_raw.get(k, 0.0))
            except Exception:
                val = 0.0
            c_scores[k] = round(max(0.0, min(1.0, val)), 4)
        computed_score = round(sum(norm_weights[k] * c_scores[k] for k in norm_weights), 4)
        if rec.get("total_score") is not None:
            try:
                claimed_s = float(rec["total_score"])
                if abs(claimed_s - computed_score) > 0.02:
                    score_drift_issues += 1
                    warnings.append(f"[{rid}] claimed total_score={claimed_s} drifts from weighted recomputation={computed_score}")
            except Exception:
                pass

        # Quote grounding
        qt = str(rec.get("evidence_quote") or "").strip()
        src_file = str(rec.get("source_file") or meta.get("source_file") or "")
        g = _ground_quote(qt, paragraphs, rid, src_file) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{rid}] evidence_quote ungrounded: {qt[:60]!r}")

        rationale = str(rec.get("rationale") or "").strip()
        if len(rationale) < 12:
            rationale_issues += 1
            warnings.append(f"[{rid}] rationale missing or too brief (<12 chars)")

        # Missing metadata honesty check
        m_gaps = list(rec.get("metadata_gaps") or [])
        if meta.get("has_missing_abstract") and not any("abstract" in str(x).lower() for x in m_gaps):
            missing_meta_issues += 1
            warnings.append(f"[{rid}] input record has missing abstract but metadata_gaps did not disclose it")
            m_gaps.append("missing_abstract")
        if meta.get("has_missing_year") and rec.get("year") is not None:
            missing_meta_issues += 1
            warnings.append(f"[{rid}] input record had missing year, verify year={rec.get('year')} was not fabricated")

        conf = str(rec.get("confidence") or "medium").strip().lower()
        if conf not in ALLOWED_CONFIDENCE:
            conf = "medium"

        norm_records.append({
            "record_id": rid,
            "title": str(rec.get("title") or meta.get("title") or ""),
            "authors": str(rec.get("authors") or meta.get("authors") or ""),
            "year": rec.get("year") if rec.get("year") is not None else meta.get("year"),
            "doi": str(rec.get("doi") or meta.get("doi") or ""),
            "venue": str(rec.get("venue") or meta.get("venue") or ""),
            "source_file": src_file,
            "decision": dec,
            "relevance": rel_lbl,
            "tier": tier,
            "criteria_scores": c_scores,
            "computed_score": computed_score,
            "criteria_hit": list(rec.get("criteria_hit") or []),
            "criteria_missed": list(rec.get("criteria_missed") or []),
            "duplicate_of": str(rec.get("duplicate_of") or "").strip(),
            "is_preprint": bool(rec.get("is_preprint", meta.get("is_preprint", False))),
            "is_synthetic_fixture": bool(rec.get("is_synthetic_fixture", meta.get("is_fixture_hint", False))),
            "confidence": conf,
            "evidence_quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
            "quote_match_level": g["level"] or "",
            "matched_paragraph_id": g["matched_pid"],
            "rationale": rationale,
            "metadata_gaps": sorted(set(str(x) for x in m_gaps if str(x).strip())),
            "tie_break_reason": "",
            "computed_rank": 0,
        })

    # Deterministic tie-broken sort
    def _rank_key(r: dict[str, Any]) -> tuple[Any, ...]:
        dec_p = DECISION_PRIORITY.get(r["decision"], 0)
        dup_pen = 0 if r["tier"] == "duplicate_superseded" else 1
        rel_p = RELEVANCE_PRIORITY.get(r["relevance"], 0)
        complete = 0 if r["metadata_gaps"] else 1
        yr = int(r["year"]) if str(r.get("year") or "").isdigit() else 0
        return (-dec_p, -dup_pen, -r["computed_score"], -rel_p, -complete, -yr, r["record_id"])

    norm_records.sort(key=_rank_key)
    for idx, r in enumerate(norm_records, start=1):
        r["computed_rank"] = idx
        # Explicit tie-break annotation whenever adjacent record shares decision & score within 0.001
        if idx > 1:
            prev = norm_records[idx - 2]
            if prev["decision"] == r["decision"] and abs(prev["computed_score"] - r["computed_score"]) <= 0.001:
                reason = (
                    f"Tied score={r['computed_score']:.4f} with {prev['record_id']}: broken by "
                    f"relevance({prev['relevance']} vs {r['relevance']}), metadata_complete({not prev['metadata_gaps']} vs {not r['metadata_gaps']}), "
                    f"year({prev['year']} vs {r['year']}), record_id."
                )
                r["tie_break_reason"] = reason
                if not prev["tie_break_reason"]:
                    prev["tie_break_reason"] = f"Tied score={prev['computed_score']:.4f} with {r['record_id']} (ranked ahead by tie-break rule)."

    # 100% coverage check
    missing_records = sorted(set(idx_records.keys()) - seen_rids)
    if missing_records:
        warnings.append(f"[coverage] {len(missing_records)} candidate record(s) omitted from screened_records[]: {missing_records[:10]}")

    # Duplicate/preprint cluster resolution check
    dup_resolutions = list(spec.get("duplicate_resolutions") or [])
    resolved_ids = set()
    for dr in dup_resolutions:
        if isinstance(dr, dict):
            resolved_ids.add(str(dr.get("canonical_record_id") or ""))
            for s in (dr.get("superseded_record_ids") or []):
                resolved_ids.add(str(s))
    for r in norm_records:
        if r["duplicate_of"] or r["tier"] == "duplicate_superseded":
            resolved_ids.add(r["record_id"])
    unresolved_dups = [dc["cluster_id"] for dc in dup_clusters if not any(rid in resolved_ids for rid in dc["record_ids"])]
    if unresolved_dups:
        warnings.append(f"[duplicates] auto-detected duplicate/preprint cluster(s) not explicitly resolved: {unresolved_dups}")

    # Conflicting opinion adjudication check
    conf_adjs = list(spec.get("conflict_adjudications") or [])
    if conflict_hints and not conf_adjs:
        warnings.append(f"[conflicts] {len(conflict_hints)} conflict/fixture hint(s) detected in /input/ but conflict_adjudications[] is empty.")

    # Finite-snapshot overclaim check
    overclaim_blob = "\n".join([
        str(spec.get("executive_summary") or ""),
        answer_md,
        " ".join(r["rationale"] for r in norm_records),
        " ".join(str(c.get("rationale") or "") for c in conf_adjs if isinstance(c, dict)),
    ])
    overclaims = _has_unnegated_overclaim(overclaim_blob)
    if overclaims:
        warnings.append(f"[overclaim] unnegated live-DB/global-recall/human-review overclaim(s): {overclaims[:5]}")

    # Unreadable quarantine check
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["all_records_screened_100pct"] = "PASS" if (norm_records and not missing_records) else "WARN"
    checks["canonical_3axis_taxonomy"] = "PASS" if taxonomy_issues == 0 else "WARN"
    checks["deterministic_score_and_tiebreak"] = "PASS" if score_drift_issues == 0 else "WARN"
    checks["duplicate_preprint_dedup_linkage"] = "PASS" if not unresolved_dups else "WARN"
    checks["conflicting_opinion_adjudication"] = "PASS" if (not conflict_hints or bool(conf_adjs)) else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["rationale_completeness"] = "PASS" if rationale_issues == 0 else "WARN"
    checks["missing_metadata_honesty"] = "PASS" if missing_meta_issues == 0 else "WARN"
    checks["finite_snapshot_no_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Write CSV & JSON artifacts
    _write_csv_lf(output_dir / "screening-results.csv", [
        "computed_rank", "record_id", "title", "year", "doi", "venue", "source_file",
        "decision", "relevance", "tier", "computed_score", "tie_break_reason",
        "duplicate_of", "is_preprint", "is_synthetic_fixture", "confidence",
        "criteria_hit", "criteria_missed", "metadata_gaps", "evidence_quote",
        "quote_verified", "rationale",
    ], [
        {
            **r,
            "criteria_hit": "; ".join(str(x) for x in r["criteria_hit"]),
            "criteria_missed": "; ".join(str(x) for x in r["criteria_missed"]),
            "metadata_gaps": "; ".join(r["metadata_gaps"]),
        }
        for r in norm_records
    ])

    dc_rows: list[dict[str, Any]] = []
    for dr in dup_resolutions:
        if isinstance(dr, dict):
            dc_rows.append({
                "entry_type": "duplicate_or_preprint",
                "entry_id": dr.get("cluster_id", ""),
                "primary_record": dr.get("canonical_record_id", ""),
                "related_records": "; ".join(str(x) for x in (dr.get("superseded_record_ids") or [])),
                "basis_or_opinions": dr.get("match_basis", ""),
                "rule_applied": dr.get("resolution_rule", ""),
                "final_action": "keep_canonical_supersede_duplicate",
            })
    for ca in conf_adjs:
        if isinstance(ca, dict):
            dc_rows.append({
                "entry_type": "conflict_adjudication",
                "entry_id": ca.get("conflict_id", ""),
                "primary_record": ca.get("record_id", ""),
                "related_records": ca.get("source_fixture", ""),
                "basis_or_opinions": ca.get("conflicting_opinions", ""),
                "rule_applied": ca.get("adjudication_rule", ""),
                "final_action": f"{ca.get('final_decision', 'maybe')} (fixture={ca.get('is_input_fixture', True)})",
            })
    _write_csv_lf(output_dir / "duplicate-and-conflict-log.csv", [
        "entry_type", "entry_id", "primary_record", "related_records",
        "basis_or_opinions", "rule_applied", "final_action",
    ], dc_rows)

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    ranked_payload = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "research_question": spec.get("research_question", m_index.get("research_question", "")),
        "scope_boundary": spec.get("scope_boundary", "Finite snapshot only; no live database, global recall, or fabricated human review claimed."),
        "scoring_weights": clean_weights,
        "normalized_weights": norm_weights,
        "tie_break_rule": spec.get("tie_break_rule", ""),
        "counts": {
            "total": len(norm_records),
            "include": sum(1 for r in norm_records if r["decision"] == "include"),
            "maybe": sum(1 for r in norm_records if r["decision"] == "maybe"),
            "exclude": sum(1 for r in norm_records if r["decision"] == "exclude"),
            "duplicates_superseded": sum(1 for r in norm_records if r["tier"] == "duplicate_superseded"),
        },
        "records": norm_records,
        "duplicate_resolutions": dup_resolutions,
        "conflict_adjudications": conf_adjs,
        "exceptions": exc_list,
    }
    write_json_lf(output_dir / "ranked-screening.json", ranked_payload)
    _emit_verify_ranking_py(output_dir)

    # Human-readable Markdown report
    cnt = ranked_payload["counts"]
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Screened 100% of {cnt['total']} candidate records: {cnt['include']} include, {cnt['maybe']} maybe (review queue), "
        f"{cnt['exclude']} exclude ({cnt['duplicates_superseded']} duplicate/superseded). Finite snapshot only."
    )).strip()
    rep = [
        f"# Literature Screening & Explainable Ranking Report — `{cid_str}`",
        "",
        f"- **Coverage**: `{cnt['total']}/{len(idx_records) or cnt['total']}` records | **Include**: `{cnt['include']}` | **Maybe**: `{cnt['maybe']}` | **Exclude**: `{cnt['exclude']}` | **Duplicates/Superseded**: `{cnt['duplicates_superseded']}` | **Verified Quotes**: `{quotes_matched}/{quotes_total}`",
        f"- **Scope Boundary**: {ranked_payload['scope_boundary']}",
        f"- **Normalized Weights**: `{json.dumps(norm_weights, ensure_ascii=False)}`",
        f"- **Tie-Break Rule**: `{ranked_payload['tie_break_rule']}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Ranked Screening Table (100% Candidate Coverage)",
        "",
        "| Rank | record_id | Decision | Relevance | Tier | Score | Year | DupOf | Confidence | Title |",
        "|---:|---|---|---|---|---:|---:|---|---|---|",
    ]
    for r in norm_records:
        rep.append(
            f"| {r['computed_rank']} | `{r['record_id']}` | **{r['decision']}** | `{r['relevance']}` | `{r['tier']}` | "
            f"`{r['computed_score']:.4f}` | {r['year'] or 'MISSING'} | `{r['duplicate_of']}` | `{r['confidence']}` | {r['title'][:80]} |"
        )
    rep.extend(["", "## 3. Per-Record Evidence & Screening Rationale", ""])
    for r in norm_records:
        rep.append(f"### #{r['computed_rank']} `{r['record_id']}` — **{r['decision'].upper()}** (`{r['relevance']}` / `{r['tier']}`, score=`{r['computed_score']:.4f}`)")
        rep.append(f"- **Title**: {r['title']} ({r['year'] or 'Year missing'}, `{r['venue'] or 'Venue N/A'}`, DOI=`{r['doi'] or 'N/A'}`)")
        rep.append(f"- **Criteria Scores**: `{json.dumps(r['criteria_scores'])}` | Hit: `{r['criteria_hit']}` | Missed: `{r['criteria_missed']}`")
        if r["tie_break_reason"]:
            rep.append(f"- **Tie-Break**: {r['tie_break_reason']}")
        if r["evidence_quote"]:
            rep.append(f"- **Evidence Quote** (verified=`{r['quote_verified']}` {r['quote_match_level']}): \"{r['evidence_quote']}\"")
        rep.append(f"- **Rationale**: {r['rationale']}")
        if r["metadata_gaps"]:
            rep.append(f"- **Metadata Gaps**: `{r['metadata_gaps']}`")
        rep.append("")
    if dup_resolutions:
        rep.extend(["## 4. Duplicate & Preprint Consolidation", ""])
        for dr in dup_resolutions:
            rep.append(f"- `{dr.get('cluster_id')}`: keep **`{dr.get('canonical_record_id')}`**, supersede `{dr.get('superseded_record_ids')}` ({dr.get('match_basis')}) — {dr.get('resolution_rule')}")
        rep.append("")
    if conf_adjs:
        rep.extend(["## 5. Conflicting Opinions & Fixture Adjudication", ""])
        for ca in conf_adjs:
            rep.append(f"- `{ca.get('conflict_id')}` (`{ca.get('record_id')}`, fixture=`{ca.get('is_input_fixture', True)}`): {ca.get('conflicting_opinions')} -> **`{ca.get('final_decision')}`** | {ca.get('rationale')}")
        rep.append("")
    if answer_md.strip():
        rep.extend(["## 6. Workorder Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "screening-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "screening-report.md",
        "screening-results.csv",
        "duplicate-and-conflict-log.csv",
        "ranked-screening.json",
        "verify_ranking.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "status": mapped_status,
        "research_question": ranked_payload["research_question"],
        "scope_boundary": ranked_payload["scope_boundary"],
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "scoring_weights": norm_weights,
        "tie_break_rule": ranked_payload["tie_break_rule"],
        "summary_counts": cnt,
        "screened_records": norm_records,
        "duplicate_resolutions": dup_resolutions,
        "conflict_adjudications": conf_adjs,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "records_screened": len(norm_records),
            "quotes_verified": f"{quotes_matched}/{quotes_total}",
            "warnings_count": len(warnings),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            raw_result[k] = v

    work_dir = pathlib.Path(args.work)
    case_path = pathlib.Path(args.case)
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
        "counts": cnt,
        "quotes_verified": f"{quotes_matched}/{quotes_total}",
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | records={cnt['total']} (inc={cnt['include']}, maybe={cnt['maybe']}, exc={cnt['exclude']}) | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Literature Screening & Explainable Ranking Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory all candidate records, detect duplicates/conflicts, dump 32 KB digest & starter spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit 10 guardrails, recompute weighted scores & tie-breaks, emit verify_ranking.py & result.json.")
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
