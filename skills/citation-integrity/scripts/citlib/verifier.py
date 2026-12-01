#!/usr/bin/env python3
"""Local source indexing, claim-evidence passage retrieval, optional online metadata verification,
and strict citation_map work-binding integrity checking ('对得上').

Runtime dependency: Python 3.9+ standard library only (auto-uses pymupdf/pypdf/pdfplumber/pdftotext
for PDFs when installed, with graceful stdlib fallback).
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple
from xml.etree import ElementTree as ET

from .common import (
    CitationToolError,
    alnum_norm,
    authors_compatible,
    contains_cjk,
    extract_year,
    normalize_arxiv,
    normalize_doi,
    normalize_title,
    parse_author_name,
    read_text,
    strict_json,
    title_tokens,
)
from .manuscript import read_docx_manuscript


# ---------- Local Source Text Extraction (PDF / DOCX / TXT / MD / HTML / Bib abstracts) ----------

def extract_pdf_pages(path: Path) -> Tuple[List[Dict[str, object]], str]:
    """Extract per-page text from PDF using best available local engine, with stdlib fallback."""
    # 1. PyMuPDF (pymupdf / fitz)
    try:
        import contextlib as _cl
        import sys as _sys
        with _cl.redirect_stdout(_sys.stderr):
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
        doc = fitz.open(str(path))
        pages = [{"page": i + 1, "text": page.get_text("text")} for i, page in enumerate(doc)]
        doc.close()
        return pages, "pymupdf"
    except Exception:
        pass

    # 2. pypdf / PyPDF2
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            pages = [{"page": i + 1, "text": (p.extract_text() or "")} for i, p in enumerate(reader.pages)]
            return pages, mod_name
        except Exception:
            pass

    # 3. pdfplumber
    try:
        import pdfplumber  # type: ignore
        with pdfplumber.open(str(path)) as pdf:
            pages = [{"page": i + 1, "text": (p.extract_text() or "")} for i, p in enumerate(pdf.pages)]
        return pages, "pdfplumber"
    except Exception:
        pass

    # 4. pdftotext CLI (poppler-utils)
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", "-layout", str(path), "-"],
                capture_output=True,
                timeout=30,
                check=True,
            )
            raw = proc.stdout.decode("utf-8", errors="replace")
            chunks = raw.split("\x0c")
            pages = [{"page": i + 1, "text": c} for i, c in enumerate(chunks) if c.strip() or i == 0]
            return pages, "pdftotext"
        except Exception:
            pass

    # 5. Pure-stdlib FlateDecode stream fallback (partial ASCII/Latin text only)
    data = path.read_bytes()
    texts: List[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, flags=re.S):
        stream = match.group(1)
        try:
            decoded = zlib.decompress(stream)
        except Exception:
            decoded = stream
        lits = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", decoded)
        if lits:
            chunk = " ".join(x.decode("latin-1", errors="ignore") for x in lits)
            if chunk.strip():
                texts.append(chunk)
    return [{"page": 1, "text": "\n".join(texts)}], "stdlib_fallback_partial"


def index_local_sources(
    source_paths: Sequence[Path],
    records: Sequence[Dict[str, object]],
) -> List[Dict[str, object]]:
    """Extract searchable page/line chunks from local files + loaded library abstracts."""
    docs: List[Dict[str, object]] = []
    expanded: List[Path] = []
    for p in source_paths:
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in {".pdf", ".txt", ".md", ".docx", ".html", ".htm"}:
                    expanded.append(child)
        elif p.is_file():
            expanded.append(p)

    for path in expanded:
        suffix = path.suffix.lower()
        chunks: List[Dict[str, object]] = []
        extractor = "text"
        if suffix == ".pdf":
            pages, extractor = extract_pdf_pages(path)
            for pg in pages:
                txt = str(pg["text"] or "").strip()
                if txt:
                    chunks.append({"locator": f"{path.name}:p.{pg['page']}", "text": txt})
        elif suffix == ".docx":
            lines, locs, _ = read_docx_manuscript(path)
            extractor = "docx-xml"
            # Group paragraphs into ~800-char searchable chunks preserving paragraph ranges
            buf: List[str] = []
            start_i = 1
            for i, ln in enumerate(lines, 1):
                if ln.strip():
                    buf.append(ln.strip())
                if sum(len(x) for x in buf) >= 700 or (i == len(lines) and buf):
                    chunks.append({"locator": f"{path.name}:para {start_i}-{i}", "text": "\n".join(buf)})
                    buf = []
                    start_i = i + 1
        else:
            raw = read_text(path)
            lines = raw.splitlines()
            extractor = "utf8-text"
            step = 15
            for i in range(0, len(lines), step):
                seg = "\n".join(lines[i : i + step]).strip()
                if seg:
                    chunks.append({"locator": f"{path.name}:line {i + 1}-{min(len(lines), i + step)}", "text": seg})

        full_preview = "\n".join(c["text"] for c in chunks[:3])[:4000]
        header_text = full_preview[:1800]
        header_years = list(dict.fromkeys(re.findall(r"\b((?:18|19|20|21)\d{2})\b", header_text)))
        docs.append({
            "path": str(path),
            "name": path.name,
            "extractor": extractor,
            "needs_ocr": suffix == ".pdf" and sum(len(c["text"]) for c in chunks) < 80,
            "chunk_count": len(chunks),
            "dois_found": list(dict.fromkeys(
                d for d in (normalize_doi(m.group(0)) for m in re.finditer(r"10\.\d{4,9}/[^\s<>\"']+", full_preview)) if d
            )),
            "arxiv_found": normalize_arxiv(full_preview),
            "header_years": header_years,
            "preview_raw": full_preview,
            "preview_norm": alnum_norm(full_preview),
            "chunks": chunks,
        })

    # Also expose library abstracts as virtual evidence sources (clearly labeled abstract-only!)
    for rec in records:
        ab = str(rec.get("abstract") or "").strip()
        if ab:
            docs.append({
                "path": f"<library-abstract>:{rec['key']}",
                "name": f"abstract:{rec['key']}",
                "extractor": "library_abstract_only",
                "bound_source_id": rec["source_id"],
                "needs_ocr": False,
                "chunk_count": 1,
                "dois_found": [rec["doi"]] if rec.get("doi") else [],
                "arxiv_found": rec.get("arxiv_id", ""),
                "preview_norm": alnum_norm(str(rec.get("title") or "") + " " + ab),
                "chunks": [{"locator": f"{rec['source_path']}:abstract({rec['key']})", "text": ab}],
            })
    return docs


def _extract_numbers(text: str) -> List[str]:
    """Extract salient quantitative numbers (percentages, decimals, p-values, multi-digit metrics)."""
    nums = re.findall(r"(?:\d+(?:\.\d+)?\s*%|p\s*[<≤=]\s*0\.\d+|\b\d+\.\d+\b|\b\d{2,}\b)", text, flags=re.I)
    # Filter out 4-digit publication years 1900-2099
    filtered = [n.strip() for n in nums if not re.fullmatch(r"(?:19|20)\d{2}", n.strip())]
    return list(dict.fromkeys(filtered))


def _query_terms(text: str) -> Set[str]:
    terms = title_tokens(text)
    for num in _extract_numbers(text):
        terms.add(num.replace(" ", "").casefold())
    return terms


def match_records_and_claims_to_sources(
    audit_report: Dict[str, object],
    records: Sequence[Dict[str, object]],
    source_paths: Sequence[Path],
) -> Dict[str, object]:
    """Bind library records to local source files and retrieve top passages + numeric flags per citation slot."""
    docs = index_local_sources(source_paths, records)
    rec_by_sid = {str(r["source_id"]): r for r in records}

    # Step 1: Match each library record to local source files
    record_to_docs: Dict[str, List[Dict[str, object]]] = {}
    for rec in records:
        sid = str(rec["source_id"])
        r_doi = str(rec.get("doi") or "")
        r_arxiv = str(rec.get("arxiv_id") or "")
        r_tnorm = str(rec.get("title_normalized") or "")
        r_tokens = title_tokens(str(rec.get("title") or ""))
        r_key_norm = alnum_norm(str(rec.get("key") or ""))

        scored: List[Tuple[float, Dict[str, object], List[str]]] = []
        for doc in docs:
            if doc.get("bound_source_id"):
                if doc["bound_source_id"] == sid:
                    scored.append((0.60, doc, ["library_abstract"]))
                continue
            score = 0.0
            reasons: List[str] = []
            if r_doi and r_doi in doc["dois_found"]:
                score += 1.0
                reasons.append("exact_doi_in_file")
            if r_arxiv and r_arxiv == doc["arxiv_found"]:
                score += 0.95
                reasons.append("exact_arxiv_in_file")
            if r_tnorm and len(r_tnorm) >= 14 and r_tnorm in doc["preview_norm"]:
                score += 0.90
                reasons.append("title_in_file_header")
            else:
                name_tokens = title_tokens(doc["name"])
                if r_key_norm and len(r_key_norm) >= 4 and r_key_norm in alnum_norm(doc["name"]):
                    score += 0.55
                    reasons.append("key_in_filename")
                if r_tokens and name_tokens:
                    overlap = len(r_tokens & name_tokens) / max(1, min(len(r_tokens), len(name_tokens)))
                    if overlap >= 0.45:
                        score += overlap * 0.55
                        reasons.append(f"filename_token_overlap:{overlap:.2f}")
            if score >= 0.50:
                scored.append((score, doc, reasons))
        scored.sort(key=lambda x: (-x[0], 0 if x[1]["extractor"] != "library_abstract_only" else 1))
        record_to_docs[sid] = [
            {
                "path": d["path"],
                "name": d["name"],
                "extractor": d["extractor"],
                "evidence_level_hint": "abstract" if d["extractor"] == "library_abstract_only" else "fulltext",
                "score": round(sc, 3),
                "reasons": rsn,
                "needs_ocr": d["needs_ocr"],
                "_doc": d,
            }
            for sc, d, rsn in scored[:3]
        ]

    # Step 1.5: Offline local metadata cross-check against matched local source headers!
    local_metadata_checks: List[Dict[str, object]] = []
    for rec in records:
        sid = str(rec["source_id"])
        bound = [b for b in record_to_docs.get(sid, []) if b["extractor"] != "library_abstract_only"]
        if not bound:
            continue
        top_b = bound[0]
        doc_obj = top_b["_doc"]
        if doc_obj.get("needs_ocr"):
            local_metadata_checks.append({
                "record_id": rec["record_id"],
                "source_id": sid,
                "key": rec["key"],
                "matched_file": doc_obj["name"],
                "status": "needs_ocr",
                "mismatches": {},
                "completions": {},
            })
            continue
        mismatches: Dict[str, object] = {}
        completions: Dict[str, object] = {}
        r_doi = str(rec.get("doi") or "")
        file_dois = list(doc_obj.get("dois_found") or [])
        if file_dois:
            if r_doi and r_doi not in file_dois:
                mismatches["doi"] = {"record": r_doi, "local_file_dois": file_dois}
            elif not r_doi:
                completions["doi"] = file_dois[0]
        r_year = str(rec.get("year") or "")
        h_years = list(doc_obj.get("header_years") or [])
        if r_year and h_years and r_year not in h_years:
            mismatches["year"] = {"record": r_year, "local_file_header_years": h_years}
        elif not r_year and len(h_years) == 1:
            completions["year"] = h_years[0]
        r_authors = rec.get("authors") or []
        p_norm = str(doc_obj.get("preview_norm") or "")
        if r_authors and p_norm:
            fa = r_authors[0]
            candidates_norm = [str(fa.get("family_norm") or ""), str(fa.get("surname_norm") or "")]
            candidates_norm.extend(str(p) for p in (fa.get("pinyin_surnames") or []))
            candidates_norm = [c for c in candidates_norm if len(c) >= 2]
            if candidates_norm and not any(c in p_norm for c in candidates_norm):
                mismatches["first_author"] = {
                    "record": str(fa.get("raw") or ""),
                    "detail": "First-author surname not found in local file header/preview.",
                }
        local_metadata_checks.append({
            "record_id": rec["record_id"],
            "source_id": sid,
            "key": rec["key"],
            "matched_file": doc_obj["name"],
            "match_reasons": top_b["reasons"],
            "status": "local_mismatch" if mismatches else "local_consistent",
            "mismatches": mismatches,
            "completions": completions,
        })

    # Step 2: For every citation slot, retrieve top matching passages + numeric cross-check
    claim_briefs: List[Dict[str, object]] = []
    for slot in audit_report.get("citation_slots", []):
        sentence_text = str(slot.get("sentence_text") or "")
        clause_text = str(slot.get("preceding_clause") or "")
        claim_text = sentence_text or clause_text
        q_terms = _query_terms(claim_text)
        claim_nums = _extract_numbers(claim_text)
        c_sids = list(slot.get("candidate_source_ids") or [])

        candidate_docs: List[Dict[str, object]] = []
        for sid in c_sids:
            candidate_docs.extend(record_to_docs.get(sid, []))
        # If no specific bound doc found, allow searching all non-abstract local files as fallback hint
        used_fallback = False
        if not candidate_docs:
            used_fallback = True
            candidate_docs = [
                {"path": d["path"], "name": d["name"], "extractor": d["extractor"],
                 "evidence_level_hint": "fulltext", "score": 0.0, "reasons": ["unmapped_corpus_search"], "_doc": d}
                for d in docs if not d.get("bound_source_id")
            ]

        passages: List[Dict[str, object]] = []
        for cdoc in candidate_docs:
            doc_obj = cdoc["_doc"]
            for chunk in doc_obj["chunks"]:
                c_txt = chunk["text"]
                c_terms = _query_terms(c_txt)
                if not q_terms:
                    ov = 0.0
                else:
                    ov = len(q_terms & c_terms) / max(1, len(q_terms))
                if ov > 0.0 or len(doc_obj["chunks"]) == 1:
                    passages.append({
                        "source_file": doc_obj["name"],
                        "locator": chunk["locator"],
                        "evidence_level_hint": cdoc["evidence_level_hint"],
                        "term_overlap": round(ov, 4),
                        "snippet": re.sub(r"\s+", " ", c_txt)[:420],
                    })
        passages.sort(key=lambda p: -float(p["term_overlap"]))
        top_passages = passages[:3]
        joined_top = " ".join(p["snippet"] for p in top_passages)
        unmatched_nums = [
            num for num in claim_nums
            if num.replace(" ", "").casefold() not in joined_top.replace(" ", "").casefold()
        ]

        claim_briefs.append({
            "citation_id": slot["citation_id"],
            "locator": slot["locator"],
            "label_or_key": slot.get("label") or slot.get("key"),
            "candidate_source_ids": c_sids,
            "linked_titles": [rec_by_sid[s]["title"] for s in c_sids if s in rec_by_sid],
            "claim_text": claim_text,
            "claim_numbers": claim_nums,
            "claim_numbers_not_in_top_passages": unmatched_nums,
            "used_unmapped_fallback": used_fallback,
            "top_passages": top_passages,
        })

    return {
        "indexed_local_files": [
            {k: v for k, v in d.items() if k not in {"chunks", "preview_norm", "preview_raw"}}
            for d in docs if not d.get("bound_source_id")
        ],
        "record_source_bindings": {
            sid: [{k: v for k, v in item.items() if k != "_doc"} for item in items]
            for sid, items in record_to_docs.items()
        },
        "local_metadata_checks": local_metadata_checks,
        "claim_evidence_briefs": claim_briefs,
        "note": (
            "Passages and local_metadata_checks are offline grounding aids. Final claim_support judgment "
            "must verify subject, predicate, conditions, numbers, and direction from the actual source."
        ),
    }


# ---------- Optional Online Metadata & Retraction Verification (Crossref / OpenAlex / arXiv) ----------

_UA = "CitationIntegritySkill/3.0 (mailto:research-citation-audit@example.org)"


def _http_get_json(url: str, timeout: float = 6.0) -> Tuple[Optional[Dict[str, object]], Optional[str]]:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace")), None
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, "http_404_not_found"
        return None, f"http_{exc.code}"
    except Exception as exc:
        return None, f"network_error:{type(exc).__name__}"


def _compare_verified_metadata(rec: Dict[str, object], remote: Dict[str, object]) -> Dict[str, object]:
    mismatches: Dict[str, Dict[str, str]] = {}
    completions: Dict[str, str] = {}
    r_title = str(rec.get("title") or "")
    v_title = str(remote.get("title") or "")
    sim = difflib.SequenceMatcher(
        None, normalize_title(r_title), normalize_title(v_title), autojunk=False
    ).ratio() if (r_title and v_title) else 0.0

    if r_title and v_title and sim < 0.75:
        mismatches["title"] = {"local": r_title, "remote": v_title, "similarity": f"{sim:.2f}"}
    elif not r_title and v_title:
        completions["title"] = v_title

    for field in ("year", "volume", "number", "pages", "container", "doi"):
        loc_val = str(rec.get(field) or "")
        rem_val = str(remote.get(field) or "")
        if not rem_val:
            continue
        if not loc_val:
            completions[field] = rem_val
        elif alnum_norm(loc_val) != alnum_norm(rem_val):
            mismatches[field] = {"local": loc_val, "remote": rem_val}

    # First author check
    loc_authors = rec.get("authors") or []
    rem_first = str(remote.get("first_author") or "")
    if loc_authors and rem_first:
        ok, _ = authors_compatible(loc_authors[0], parse_author_name(rem_first))
        if not ok:
            mismatches["first_author"] = {"local": str(loc_authors[0]["raw"]), "remote": rem_first}

    return {"title_similarity": round(sim, 4), "mismatches": mismatches, "field_completions": completions}


def _parse_crossref_message(msg: Dict[str, object]) -> Dict[str, object]:
    titles = msg.get("title") or []
    title = str(titles[0]) if isinstance(titles, list) and titles else ""
    containers = msg.get("container-title") or []
    container = str(containers[0]) if isinstance(containers, list) and containers else ""
    year = ""
    for date_key in ("published-print", "published-online", "issued", "created"):
        part = msg.get(date_key)
        if isinstance(part, dict) and part.get("date-parts"):
            dp = part["date-parts"]
            if dp and dp[0]:
                year = str(dp[0][0])
                break
    authors = msg.get("author") or []
    first_auth = ""
    if isinstance(authors, list) and authors and isinstance(authors[0], dict):
        fam = str(authors[0].get("family", "")).strip()
        giv = str(authors[0].get("given", "")).strip()
        first_auth = f"{fam}, {giv}".strip(", ") if fam else str(authors[0].get("name", ""))
    updates = msg.get("update-to") or []
    is_retracted = any(
        isinstance(u, dict) and "retract" in str(u.get("type", "")).casefold()
        for u in (updates if isinstance(updates, list) else [])
    )
    relation = msg.get("relation") or {}
    published_doi = ""
    if isinstance(relation, dict):
        for rel_key in ("is-preprint-of", "has-version"):
            rels = relation.get(rel_key)
            if isinstance(rels, list) and rels and isinstance(rels[0], dict) and rels[0].get("id-type") == "doi":
                published_doi = normalize_doi(str(rels[0].get("id", "")))
                break
    return {
        "provider": "crossref",
        "doi": normalize_doi(str(msg.get("DOI", ""))),
        "title": title,
        "year": year,
        "first_author": first_auth,
        "container": container,
        "volume": str(msg.get("volume", "")),
        "number": str(msg.get("issue", "")),
        "pages": str(msg.get("page", "")),
        "is_retracted": is_retracted,
        "published_version_doi": published_doi,
    }


def _http_get_text(url: str, timeout: float = 6.0) -> Tuple[Optional[str], Optional[str]]:
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace"), None
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, "http_404_not_found"
        return None, f"http_{exc.code}"
    except Exception as exc:
        return None, f"network_error:{type(exc).__name__}"


def _parse_openalex_work(work: Dict[str, object]) -> Dict[str, object]:
    title = str(work.get("title") or work.get("display_name") or "")
    doi = normalize_doi(str(work.get("doi") or ""))
    year = str(work.get("publication_year") or "")
    authorships = work.get("authorships") or []
    first_auth = ""
    if isinstance(authorships, list) and authorships and isinstance(authorships[0], dict):
        author_obj = authorships[0].get("author") or {}
        if isinstance(author_obj, dict):
            first_auth = str(author_obj.get("display_name") or "")
    primary_loc = work.get("primary_location") or {}
    source_obj = primary_loc.get("source") if isinstance(primary_loc, dict) else {}
    container = str(source_obj.get("display_name") or "") if isinstance(source_obj, dict) else ""
    biblio = work.get("biblio") or {}
    vol = str(biblio.get("volume") or "") if isinstance(biblio, dict) else ""
    num = str(biblio.get("issue") or "") if isinstance(biblio, dict) else ""
    fp = str(biblio.get("first_page") or "") if isinstance(biblio, dict) else ""
    lp = str(biblio.get("last_page") or "") if isinstance(biblio, dict) else ""
    pages = f"{fp}-{lp}" if (fp and lp and fp != lp) else fp
    return {
        "provider": "openalex",
        "doi": doi,
        "title": title,
        "year": year,
        "first_author": first_auth,
        "container": container,
        "volume": vol,
        "number": num,
        "pages": pages,
        "is_retracted": bool(work.get("is_retracted")),
        "published_version_doi": "",
    }


def _query_arxiv_api(arxiv_id: str, timeout: float = 6.0) -> Tuple[Optional[Dict[str, object]], str, Optional[str]]:
    url = f"https://export.arxiv.org/api/query?id_list={urllib.parse.quote(arxiv_id, safe='')}"
    xml_text, err = _http_get_text(url, timeout=timeout)
    if not xml_text:
        return None, url, err
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None, url, "arxiv_xml_parse_error"
    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    entry = root.find("atom:entry", ns)
    if entry is None:
        return None, url, "not_found"
    title_el = entry.find("atom:title", ns)
    title = re.sub(r"\s+", " ", (title_el.text or "")).strip() if title_el is not None else ""
    if not title or title.lower() == "error":
        return None, url, "not_found"
    pub_el = entry.find("atom:published", ns)
    year = extract_year(pub_el.text or "") if pub_el is not None else ""
    author_el = entry.find("atom:author/atom:name", ns)
    first_auth = (author_el.text or "").strip() if author_el is not None else ""
    doi_el = entry.find("arxiv:doi", ns)
    pub_doi = normalize_doi(doi_el.text or "") if doi_el is not None else ""
    return {
        "provider": "arxiv",
        "doi": pub_doi or f"10.48550/arxiv.{arxiv_id.lower()}",
        "title": title,
        "year": year,
        "first_author": first_auth,
        "container": "arXiv",
        "volume": "",
        "number": "",
        "pages": "",
        "is_retracted": False,
        "published_version_doi": pub_doi,
    }, url, None


def verify_metadata_online(
    records: Sequence[Dict[str, object]],
    timeout: float = 6.0,
    max_records: int = 50,
) -> Dict[str, object]:
    """Verify record existence, DOI alignment, retractions, and published versions via Crossref -> arXiv -> OpenAlex."""
    results: List[Dict[str, object]] = []
    network_failures = 0
    aborted_offline = False

    for idx, rec in enumerate(records[:max_records]):
        if network_failures >= 3:
            aborted_offline = True
            results.append({
                "record_id": rec["record_id"],
                "source_id": rec["source_id"],
                "key": rec["key"],
                "metadata_status": "not_checked",
                "reason": "network_unavailable_skipped_remaining",
            })
            continue

        doi = str(rec.get("doi") or "")
        arxiv_id = str(rec.get("arxiv_id") or "")
        title = str(rec.get("title") or "")
        remote: Optional[Dict[str, object]] = None
        query_url = ""
        err: Optional[str] = None

        # Channel 1: Crossref (by DOI or title)
        if doi and not doi.startswith("10.48550/arxiv"):
            query_url = f"https://api.crossref.org/works/{urllib.parse.quote(doi, safe='')}"
            data, err = _http_get_json(query_url, timeout=timeout)
            if data and isinstance(data.get("message"), dict):
                remote = _parse_crossref_message(data["message"])
            elif err and err.startswith("network_error"):
                network_failures += 1
        elif arxiv_id:
            # Channel 2: arXiv API (for preprints & discovering published DOI)
            remote, query_url, err = _query_arxiv_api(arxiv_id, timeout=timeout)
            if err and err.startswith("network_error"):
                network_failures += 1
        elif title:
            q = urllib.parse.quote(f"{title} {rec.get('first_author', '')}".strip())
            query_url = f"https://api.crossref.org/works?query.bibliographic={q}&rows=1"
            data, err = _http_get_json(query_url, timeout=timeout)
            if data and isinstance(data.get("message"), dict):
                items = data["message"].get("items") or []
                if isinstance(items, list) and items:
                    cand = _parse_crossref_message(items[0])
                    if difflib.SequenceMatcher(None, normalize_title(title), normalize_title(str(cand["title"])), autojunk=False).ratio() >= 0.85:
                        remote = cand
            elif err and err.startswith("network_error"):
                network_failures += 1

        # Channel 3: OpenAlex fallback when Crossref/arXiv found no record (and network is still up)
        if remote is None and network_failures < 3 and (doi or title):
            if doi:
                oa_url = f"https://api.openalex.org/works/https://doi.org/{urllib.parse.quote(doi, safe='')}"
                oa_data, oa_err = _http_get_json(oa_url, timeout=timeout)
                if oa_data and isinstance(oa_data, dict) and oa_data.get("id"):
                    remote = _parse_openalex_work(oa_data)
                    query_url = oa_url
                    err = None
                elif oa_err and oa_err.startswith("network_error"):
                    network_failures += 1
            elif title:
                oa_url = f"https://api.openalex.org/works?search={urllib.parse.quote(title)}&per-page=1"
                oa_data, oa_err = _http_get_json(oa_url, timeout=timeout)
                if oa_data and isinstance(oa_data.get("results"), list) and oa_data["results"]:
                    cand = _parse_openalex_work(oa_data["results"][0])
                    if difflib.SequenceMatcher(None, normalize_title(title), normalize_title(str(cand["title"])), autojunk=False).ratio() >= 0.85:
                        remote = cand
                        query_url = oa_url
                        err = None
                elif oa_err and oa_err.startswith("network_error"):
                    network_failures += 1

        if remote:
            cmp = _compare_verified_metadata(rec, remote)
            if doi and cmp["title_similarity"] < 0.70 and title:
                status = "doi_title_mismatch"
            elif remote.get("is_retracted"):
                status = "retracted_warning"
            elif cmp["mismatches"]:
                status = "field_conflict"
            else:
                status = "verified"
            results.append({
                "record_id": rec["record_id"],
                "source_id": rec["source_id"],
                "key": rec["key"],
                "metadata_status": status,
                "provider": remote["provider"],
                "query_url": query_url,
                "is_retracted": remote.get("is_retracted", False),
                "published_version_doi": remote.get("published_version_doi", ""),
                "comparison": cmp,
                "remote_metadata": remote,
            })
        else:
            status = "unresolved" if (err and err.startswith("network_error")) else "not_found"
            results.append({
                "record_id": rec["record_id"],
                "source_id": rec["source_id"],
                "key": rec["key"],
                "metadata_status": status,
                "query_url": query_url,
                "error": err or "no_matching_record",
            })

    return {
        "checked_count": len(results),
        "aborted_offline": aborted_offline,
        "summary": {
            "verified": sum(1 for r in results if r["metadata_status"] == "verified"),
            "field_conflict": sum(1 for r in results if r["metadata_status"] == "field_conflict"),
            "doi_title_mismatch": sum(1 for r in results if r["metadata_status"] == "doi_title_mismatch"),
            "retracted_warning": sum(1 for r in results if r["metadata_status"] == "retracted_warning"),
            "not_found": sum(1 for r in results if r["metadata_status"] == "not_found"),
            "unresolved_or_offline": sum(1 for r in results if r["metadata_status"] in {"unresolved", "not_checked"}),
        },
        "results": results,
        "note": "not_found or network_error never proves fabrication alone; confirm via publisher or local PDF.",
    }


# ---------- Strict citation_map.json Work-Binding & Evidence Integrity Validator ----------

VALID_CLAIM_SUPPORT = {"supported", "partially_supported", "unsupported", "indeterminate", "not_applicable"}
VALID_EVIDENCE_LEVEL = {"fulltext", "abstract", "metadata_only", "provided_material", "not_checked"}


def validate_citation_map(
    audit_report: Dict[str, object],
    records: Sequence[Dict[str, object]],
    citation_map_path: Path,
) -> Dict[str, object]:
    """Verify citation_map coverage, work-binding integrity (anti-source-swap!), and evidence honesty."""
    raw = strict_json(read_text(citation_map_path))
    if isinstance(raw, dict) and isinstance(raw.get("citations"), list):
        rows = raw["citations"]
    elif isinstance(raw, list):
        rows = raw
    else:
        raise CitationToolError(f"{citation_map_path}: expected JSON array or {{\"citations\": [...]}}")

    slots = list(audit_report.get("citation_slots") or [])
    slot_by_cid = {str(s["citation_id"]): s for s in slots}
    rec_by_sid = {str(r["source_id"]): r for r in records}

    # Index slots by (locator, label/key) for flexible matching when citation_id is omitted
    slots_by_loc_lbl: Dict[Tuple[str, str], List[Dict[str, object]]] = {}
    for s in slots:
        lbl = str(s.get("label") or s.get("key") or "")
        slots_by_loc_lbl.setdefault((str(s["locator"]), lbl), []).append(s)

    covered_cids: Set[str] = set()
    invalid: List[Dict[str, object]] = []
    needs_review: List[Dict[str, object]] = []
    review_hints: List[Dict[str, object]] = []

    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            invalid.append({"row_index": idx, "reason": "citation_map row must be an object"})
            continue

        # 1. Resolve which manuscript citation slot this row binds to
        slot: Optional[Dict[str, object]] = None
        cid = str(row.get("citation_id") or "")
        if cid and cid in slot_by_cid:
            slot = slot_by_cid[cid]
        else:
            loc = str(row.get("manuscript_locator") or row.get("locator") or "")
            lbl = str(row.get("new_label") or row.get("label") or row.get("key") or "")
            cands = slots_by_loc_lbl.get((loc, lbl), [])
            if len(cands) == 1:
                slot = cands[0]
            elif len(cands) > 1:
                # Disambiguate repeated label on same line via char_start or occurrence_index
                cs = row.get("char_start")
                occ = row.get("occurrence_index")
                if cs is not None:
                    slot = next((c for c in cands if c["char_start"] == cs), None)
                elif occ is not None:
                    slot = next((c for c in cands if c["occurrence_index"] == occ), None)
                else:
                    invalid.append({
                        "row_index": idx,
                        "locator": loc,
                        "label": lbl,
                        "reason": "ambiguous_same_line_repeat_missing_citation_id_or_char_start",
                    })
                    continue

        if slot is None:
            invalid.append({
                "row_index": idx,
                "citation_id": cid,
                "reason": "slot_not_found_in_final_manuscript",
            })
            continue

        scid = str(slot["citation_id"])
        if scid in covered_cids:
            invalid.append({"row_index": idx, "citation_id": scid, "reason": "duplicate_mapping_for_same_slot"})
            continue

        # 2. Validate enum fields & honesty constraints
        support = str(row.get("claim_support") or "")
        elevel = str(row.get("evidence_level") or "")
        if support not in VALID_CLAIM_SUPPORT:
            invalid.append({"row_index": idx, "citation_id": scid, "reason": f"invalid_claim_support:{support}"})
            continue
        if elevel not in VALID_EVIDENCE_LEVEL:
            invalid.append({"row_index": idx, "citation_id": scid, "reason": f"invalid_evidence_level:{elevel}"})
            continue
        if support == "supported" and elevel in {"metadata_only", "not_checked"}:
            invalid.append({
                "row_index": idx,
                "citation_id": scid,
                "reason": "cannot_mark_supported_with_metadata_only_or_not_checked",
            })
            continue

        # 3. STRICT ANTI-SOURCE-SWAP CHECK: source_id must belong to this slot's bound work!
        sid = row.get("source_id")
        cand_sids = list(slot.get("candidate_source_ids") or [])
        if sid is not None and str(sid):
            sid_s = str(sid)
            if records and sid_s not in rec_by_sid:
                invalid.append({"row_index": idx, "citation_id": scid, "source_id": sid_s, "reason": "unknown_source_id_not_in_library"})
                continue
            if cand_sids and sid_s not in cand_sids:
                invalid.append({
                    "row_index": idx,
                    "citation_id": scid,
                    "source_id": sid_s,
                    "expected_candidate_source_ids": cand_sids,
                    "reason": "source_id_does_not_match_cited_reference_entry_possible_swap",
                })
                continue

        # 4. Optional work_id consistency check
        wid = row.get("work_id")
        if wid and sid and str(sid) in rec_by_sid:
            rec_wid = rec_by_sid[str(sid)].get("work_id")
            if rec_wid and str(wid) != str(rec_wid):
                invalid.append({
                    "row_index": idx,
                    "citation_id": scid,
                    "work_id": wid,
                    "expected_work_id": rec_wid,
                    "reason": "work_id_mismatch_with_bound_record",
                })
                continue

        # 5. Non-blocking cross-check hint if source_quote provided with different percentages
        quote = str(row.get("source_quote") or row.get("evidence_excerpt") or "")
        claim = str(row.get("claim_text") or "")
        if quote and claim:
            c_pcts = set(re.findall(r"\d+(?:\.\d+)?\s*%", claim))
            q_pcts = set(re.findall(r"\d+(?:\.\d+)?\s*%", quote))
            if c_pcts and q_pcts and not (c_pcts & q_pcts):
                review_hints.append({
                    "citation_id": scid,
                    "hint": "percentage_differs_between_claim_and_source_quote",
                    "claim_percentages": sorted(c_pcts),
                    "quote_percentages": sorted(q_pcts),
                })

        covered_cids.add(scid)
        if support in {"indeterminate", "unsupported", "partially_supported"}:
            needs_review.append({
                "citation_id": scid,
                "claim_support": support,
                "evidence_level": elevel,
                "rationale": row.get("rationale", ""),
            })

    missing = [
        {
            "citation_id": s["citation_id"],
            "locator": s["locator"],
            "label_or_key": s.get("label") or s.get("key"),
            "occurrence_index": s["occurrence_index"],
            "char_start": s["char_start"],
        }
        for s in slots
        if str(s["citation_id"]) not in covered_cids
    ]

    return {
        "total_slots": len(slots),
        "covered_slots": len(covered_cids),
        "missing_count": len(missing),
        "invalid_count": len(invalid),
        "needs_review_count": len(needs_review),
        "missing": missing,
        "invalid": invalid,
        "needs_review": needs_review,
        "review_hints": review_hints,
        "status": "passed" if (not missing and not invalid) else "issues_found",
    }
