#!/usr/bin/env python3
"""Deterministic Systematic Literature Review Engine (Python 3.9+ stdlib core).

Commands:
  - init  : Index actual /input files (JSON/CSV/TSV/MD/TXT/BibTeX/RIS/JATS XML/PDF/DOCX),
            detect exact & near duplicates, check full-text availability, emit case-brief.md,
            review-spec.starter.json, material-index.json, and honest early partial checkpoint.
  - build : Validate boolean search syntax & run local corpus dry-run recall check, verify
            versioned IC/EC clause priority, recompute PRISMA 2020 flow conservation, compute
            dual-pass Cohen's kappa, audit quality/RoB appraisal evidence, perform 5-level
            lossless quote alignment + unit/subject drift & bounded-scope overclaim checks,
            and write all /app/output deliverables strictly aligned with output_contract.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
from collections import Counter, defaultdict
import csv
import difflib
import hashlib
import io
import json
import math
import pathlib
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (  # noqa: E402
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    extract_numeric_tokens,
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

ENGINE_VERSION = "2.0.0"
TEXT_EXTS = {".md", ".txt", ".csv", ".tsv", ".json", ".bib", ".ris", ".xml", ".html", ".htm", ".yaml", ".yml"}
DOC_EXTS = {".pdf", ".docx"}
SKIP_NAMES = {".checkpoint_sha", ".ds_store", "thumbs.db"}
VALID_TA_DECISIONS = {"include", "exclude", "duplicate", "removed_other", "uncertain"}
VALID_FT_DECISIONS = {"include", "exclude", "not_retrieved", "not_applicable", "uncertain"}
VALID_ROB_LEVELS = {"low", "some_concerns", "moderate", "high", "critical", "unclear", "not_applicable"}
VAGUE_QUALITY_ONLY = re.compile(
    r"^(质量较高|质量较好|质量一般|质量较低|质量差|高质量|低质量|中等质量|high quality|good quality|low quality|moderate quality|fair|poor)\s*[.。!！]?$",
    re.I,
)
GLOBAL_OVERCLAIM_RE = [
    ("global_completeness", re.compile(r"\b(all published studies (worldwide|to date|ever)|exhaustive global coverage|no other studies exist)\b|(涵盖全球所有已发表|穷尽全部文献|全球范围内无其他研究)", re.I)),
    ("absolute_novelty", re.compile(r"\b(the (very )?first study ever|proven completely novel globally|unprecedented worldwide)\b|(全球首次证明|绝对原创|国内外尚无任何相关)", re.I)),
    ("unexecuted_online_claim", re.compile(r"\b(we queried live pubmed api|live online search retrieved \d{3,}|downloaded all full[- ]texts from web)\b|(已在线联网检索.*获取全文|通过实时数据库接口下载了全部)", re.I)),
    ("completed_experiment_claim", re.compile(r"\b(we conducted the clinical trial|wet[- ]lab experiments confirmed|we completed prospective patient recruitment)\b|(本综述已完成临床实验|已完成受试者招募并测得)", re.I)),
]
UNIT_PAT = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*(%|ppm|ppb|mg/m[lL]|mg/[lL]|ug/[lL]|μg/[lL]|ng/m[lL]|mol/[lL]|mM|μM|nM|kPa|MPa|GPa|mV|V|mA|A|nm|μm|um|mm|cm|m|kg|g|mg|μg|ng|h|hr|hrs|min|s|ms|days?|weeks?|months?|years?|°C|K|Hz|kHz|MHz|eV|kcal/mol|kJ/mol)\b"
)


def _ltag(elem_or_tag: Any) -> str:
    """Safe XML local tag helper accepting str or ET.Element."""
    raw = elem_or_tag if isinstance(elem_or_tag, str) else getattr(elem_or_tag, "tag", "")
    s = str(raw or "")
    return s.rsplit("}", 1)[-1].lower() if "}" in s else s.lower()


def _elem_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    return re.sub(r"\s+", " ", "".join(elem.itertext())).strip()


def _norm_doi(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if not s:
        return ""
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s)
    s = re.sub(r"^doi:\s*", "", s)
    s = s.strip(" .;,)\"'")
    return s if s.startswith("10.") and "/" in s else ""


def _norm_title_tokens(raw: Any) -> set[str]:
    s = str(raw or "").lower()
    s = re.sub(r"[^\w\u4e00-\u9fff]+", " ", s)
    toks = [t for t in s.split() if len(t) >= 2]
    return set(toks)


def _norm_title_key(raw: Any) -> str:
    s = str(raw or "").lower()
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s)


def _parse_year(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", str(raw))
    return int(m.group(1)) if m else None


def _write_csv_lf(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        clean = {}
        for k in fieldnames:
            v = row.get(k, "")
            if isinstance(v, (list, dict)):
                clean[k] = json.dumps(v, ensure_ascii=False)
            elif v is None:
                clean[k] = ""
            else:
                clean[k] = str(v).replace("\r\n", " ").replace("\n", " ")
        writer.writerow(clean)
    write_text_lf(path, buf.getvalue())


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _read_docx_paragraphs(path: pathlib.Path) -> list[tuple[str, str]]:
    """Zero-dependency DOCX text reader via zipfile + ElementTree."""
    out: list[tuple[str, str]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return out
            root = ET.fromstring(zf.read("word/document.xml"))
        p_idx = 0
        for el in root.iter():
            if _ltag(el) == "p":
                txt = _elem_text(el)
                if txt:
                    p_idx += 1
                    out.append((f"docx:p{p_idx}", txt))
    except Exception:
        return out
    return out


def _read_pdf_pages(path: pathlib.Path) -> tuple[list[tuple[str, str]], str | None]:
    fitz_mod = try_import_pymupdf()
    if fitz_mod is None:
        return [], "pymupdf_unavailable"
    out: list[tuple[str, str]] = []
    try:
        doc = fitz_mod.open(str(path))
        try:
            for i, page in enumerate(doc, start=1):
                txt = (page.get_text("text") or "").strip()
                if txt:
                    for j, block in enumerate(re.split(r"\n\s*\n", txt), start=1):
                        b = re.sub(r"\s+", " ", block).strip()
                        if b:
                            out.append((f"page{i}:p{j}", b))
        finally:
            doc.close()
    except Exception as exc:
        return [], f"pdf_read_error:{exc}"
    return out, None


def _read_jats_or_xml(path: pathlib.Path) -> tuple[list[tuple[str, str]], dict[str, Any] | None]:
    """Extract paragraph segments and optional bibliography record from JATS/PubMed XML."""
    segs: list[tuple[str, str]] = []
    meta: dict[str, Any] | None = None
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        root = ET.fromstring(raw)
    except Exception:
        return segs, None

    title, abstract_parts, doi, year_val, authors = "", [], "", None, []
    p_idx = 0
    for el in root.iter():
        lt = _ltag(el)
        if lt in ("article-title", "title") and not title:
            t = _elem_text(el)
            if len(t) >= 5:
                title = t
        elif lt == "article-id" and el.attrib.get("pub-id-type", "").lower() == "doi" and not doi:
            doi = _norm_doi(_elem_text(el))
        elif lt in ("pub-date", "date") and year_val is None:
            for ch in el:
                if _ltag(ch) == "year":
                    year_val = _parse_year(_elem_text(ch))
                    break
        elif lt == "contrib" and el.attrib.get("contrib-type", "author").lower() == "author":
            nm = _elem_text(el)
            if nm and len(authors) < 12:
                authors.append(nm)
        elif lt == "abstract":
            ab = _elem_text(el)
            if ab:
                abstract_parts.append(ab)
        elif lt in ("p", "caption"):
            txt = _elem_text(el)
            if txt and len(txt) >= 12:
                p_idx += 1
                pid = el.attrib.get("id") or f"xml:p{p_idx}"
                segs.append((str(pid), txt))
    if title or abstract_parts:
        meta = {
            "title": title or path.stem,
            "authors": "; ".join(authors),
            "year": year_val,
            "doi": doi,
            "abstract": " ".join(abstract_parts),
            "full_text_available": len(segs) >= 5,
            "source_file": path.name,
        }
    return segs, meta


def _parse_bibtex(text: str, rel_file: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for m in re.finditer(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,", text):
        etype, key = m.group(1).lower(), m.group(2).strip()
        if etype in ("comment", "preamble", "string"):
            continue
        start = m.end()
        depth, i = 1, start
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            i += 1
        body = text[start:max(start, i - 1)]
        fields: dict[str, str] = {}
        for fm in re.finditer(r"([A-Za-z0-9_-]+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|\d+)", body, re.S):
            fk = fm.group(1).lower()
            fv = fm.group(2).strip()
            if (fv.startswith("{") and fv.endswith("}")) or (fv.startswith('"') and fv.endswith('"')):
                fv = fv[1:-1]
            fields[fk] = re.sub(r"\s+", " ", fv).strip()
        records.append({
            "record_id": key,
            "title": fields.get("title", ""),
            "authors": fields.get("author", ""),
            "year": _parse_year(fields.get("year")),
            "doi": _norm_doi(fields.get("doi")),
            "journal": fields.get("journal") or fields.get("booktitle") or "",
            "abstract": fields.get("abstract", ""),
            "keywords": fields.get("keywords", ""),
            "study_type": etype,
            "language": fields.get("language", ""),
            "database": fields.get("database") or rel_file,
            "url": fields.get("url", ""),
            "full_text_available": False,
            "origin_file": rel_file,
        })
    return records


def _parse_ris(text: str, rel_file: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, list[str]] = defaultdict(list)
    idx = 0
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "ER":
            if cur:
                idx += 1
                records.append({
                    "record_id": (cur.get("ID") or cur.get("AN") or [f"RIS-{idx:03d}"])[0],
                    "title": (cur.get("TI") or cur.get("T1") or [""])[0],
                    "authors": "; ".join(cur.get("AU") or cur.get("A1") or []),
                    "year": _parse_year((cur.get("PY") or cur.get("Y1") or [""])[0]),
                    "doi": _norm_doi((cur.get("DO") or [""])[0]),
                    "journal": (cur.get("JO") or cur.get("JF") or cur.get("T2") or [""])[0],
                    "abstract": " ".join(cur.get("AB") or cur.get("N2") or []),
                    "keywords": "; ".join(cur.get("KW") or []),
                    "study_type": (cur.get("TY") or [""])[0],
                    "language": (cur.get("LA") or [""])[0],
                    "database": (cur.get("DB") or [rel_file])[0],
                    "url": (cur.get("UR") or [""])[0],
                    "full_text_available": False,
                    "origin_file": rel_file,
                })
                cur = defaultdict(list)
        else:
            cur[tag].append(val)
    return records


def _coerce_record_dict(obj: dict[str, Any], rel_file: str, fallback_idx: int) -> dict[str, Any] | None:
    if not isinstance(obj, dict):
        return None
    low = {str(k).lower(): v for k, v in obj.items()}
    bib_signals = ("title", "paper_title", "article_title", "citation", "doi", "abstract", "record_id", "study_id", "source_id", "pmid", "arxiv_id")
    if not any(low.get(k) for k in bib_signals):
        return None
    rid = str(
        low.get("record_id") or low.get("study_id") or low.get("source_id")
        or low.get("id") or low.get("ref_id") or low.get("paper_id")
        or f"REC-{fallback_idx:03d}"
    ).strip()
    title = str(low.get("title") or low.get("paper_title") or low.get("article_title") or low.get("name") or "").strip()
    authors_raw = low.get("authors") or low.get("author") or ""
    if isinstance(authors_raw, list):
        authors = "; ".join(str(a.get("name") if isinstance(a, dict) else a) for a in authors_raw)
    else:
        authors = str(authors_raw).strip()
    kw_raw = low.get("keywords") or low.get("terms") or low.get("tags") or ""
    keywords = "; ".join(str(x) for x in kw_raw) if isinstance(kw_raw, list) else str(kw_raw).strip()
    ft_flag = low.get("full_text_available")
    ft_text = str(low.get("full_text") or low.get("body") or low.get("text") or "").strip()
    ft_file = str(low.get("file") or low.get("path") or low.get("local_file") or low.get("artifact") or "").strip()
    if isinstance(ft_flag, bool):
        has_ft = ft_flag
    elif isinstance(ft_flag, str) and ft_flag.lower() in ("true", "yes", "1", "available", "是"):
        has_ft = True
    elif isinstance(ft_flag, str) and ft_flag.lower() in ("false", "no", "0", "unavailable", "missing", "否"):
        has_ft = False
    else:
        has_ft = len(ft_text) >= 400
    return {
        "record_id": rid,
        "source_id": str(low.get("source_id") or rid),
        "title": title,
        "authors": authors,
        "year": _parse_year(low.get("year") or low.get("pub_year") or low.get("date") or low.get("published")),
        "doi": _norm_doi(low.get("doi") or low.get("url")),
        "pmid": str(low.get("pmid") or "").strip(),
        "arxiv_id": str(low.get("arxiv_id") or low.get("arxiv") or "").strip(),
        "journal": str(low.get("journal") or low.get("venue") or low.get("publisher") or "").strip(),
        "abstract": str(low.get("abstract") or low.get("summary") or low.get("snippet") or "").strip(),
        "keywords": keywords,
        "study_type": str(low.get("study_type") or low.get("design") or low.get("type") or low.get("publication_type") or "").strip(),
        "language": str(low.get("language") or low.get("lang") or "").strip(),
        "database": str(low.get("database") or low.get("source_db") or low.get("origin") or rel_file).strip(),
        "url": str(low.get("url") or low.get("link") or "").strip(),
        "local_file": ft_file,
        "full_text_available": has_ft,
        "origin_file": rel_file,
        "body_excerpt": ft_text[:2000] if ft_text else "",
    }


def _extract_records_from_markdown(text: str, rel_file: str) -> list[dict[str, Any]]:
    """Extract bibliographic records from Markdown pipe tables or headed record blocks."""
    out: list[dict[str, Any]] = []
    lines = text.splitlines()
    # 1) Pipe tables with bib-like columns
    i = 0
    while i + 2 < len(lines):
        if "|" in lines[i] and re.match(r"^\s*\|?[\s:-]+\|[\s|:-]+$", lines[i + 1]):
            hdr = [c.strip().strip("*` ") for c in lines[i].strip().strip("|").split("|")]
            hdr_low = [h.lower() for h in hdr]
            if any(any(k in h for k in ("title", "paper", "study", "record", "source", "doi", "题名", "论文", "文献")) for h in hdr_low):
                j = i + 2
                row_i = 0
                while j < len(lines) and "|" in lines[j] and lines[j].strip():
                    cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                    if len(cells) >= 2:
                        row_i += 1
                        row_dict = {hdr[k]: cells[k] for k in range(min(len(hdr), len(cells)))}
                        rec = _coerce_record_dict(row_dict, rel_file, row_i)
                        if rec and (rec["title"] or rec["doi"] or rec["abstract"]):
                            out.append(rec)
                    j += 1
                i = j
                continue
        i += 1
    if out:
        return out

    # 2) Headed record sections (e.g., ## Record 1 / ### Study S1 / ### Source 01)
    sec_re = re.compile(r"^#{2,4}\s+(?:(?:Record|Study|Source|Paper|Article|文献|记录|来源)\s*[#＃:-]?\s*)?([A-Za-z0-9_-]{1,24})\s*[:：\-—|]?\s*(.*)$", re.I)
    blocks: list[tuple[str, str, list[str]]] = []
    cur_id, cur_title, cur_lines = "", "", []
    for ln in lines:
        m = sec_re.match(ln.strip())
        if m and re.search(r"(?:record|study|source|paper|article|rec[-_]|s\d+|r\d+|文献|记录|来源)", ln, re.I):
            if cur_id:
                blocks.append((cur_id, cur_title, cur_lines))
            cur_id = m.group(1).strip()
            cur_title = m.group(2).strip()
            cur_lines = []
        elif cur_id:
            cur_lines.append(ln)
    if cur_id:
        blocks.append((cur_id, cur_title, cur_lines))
    if len(blocks) >= 2:
        for idx, (bid, btitle, blines) in enumerate(blocks, start=1):
            body = "\n".join(blines).strip()
            dm = re.search(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", body)
            ym = _parse_year(btitle + " " + body[:300])
            ft_hint = len(body) >= 900 and not re.search(r"(full[- ]text\s*(unavailable|missing|not provided)|无全文|仅摘要)", body, re.I)
            out.append({
                "record_id": bid if len(bid) >= 2 else f"MD-{idx:03d}",
                "source_id": bid if len(bid) >= 2 else f"MD-{idx:03d}",
                "title": btitle or (blines[0].strip()[:180] if blines else bid),
                "authors": "",
                "year": ym,
                "doi": _norm_doi(dm.group(1)) if dm else "",
                "pmid": "", "arxiv_id": "", "journal": "",
                "abstract": body[:900].replace("\n", " "),
                "keywords": "", "study_type": "", "language": "",
                "database": rel_file, "url": "", "local_file": rel_file,
                "full_text_available": ft_hint,
                "origin_file": rel_file, "body_excerpt": body[:2000],
            })
    return out


def _extract_records_from_json(data: Any, rel_file: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    list_keys = ("records", "studies", "papers", "sources", "articles", "corpus", "references", "citations", "items", "literature", "candidates", "documents")
    if isinstance(data, list):
        for i, item in enumerate(data, start=1):
            rec = _coerce_record_dict(item, rel_file, i)
            if rec and (rec["title"] or rec["doi"] or rec["abstract"]):
                out.append(rec)
    elif isinstance(data, dict):
        for lk in list_keys:
            val = data.get(lk)
            if isinstance(val, list) and val and isinstance(val[0], dict):
                for i, item in enumerate(val, start=1):
                    rec = _coerce_record_dict(item, rel_file, i)
                    if rec and (rec["title"] or rec["doi"] or rec["abstract"]):
                        out.append(rec)
        if not out:
            for k, val in data.items():
                if isinstance(val, dict):
                    for lk in list_keys:
                        sub = val.get(lk)
                        if isinstance(sub, list) and sub and isinstance(sub[0], dict):
                            for i, item in enumerate(sub, start=1):
                                rec = _coerce_record_dict(item, f"{rel_file}#{k}.{lk}", i)
                                if rec and (rec["title"] or rec["doi"] or rec["abstract"]):
                                    out.append(rec)
    return out


def _detect_duplicates(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Exact DOI/PMID/arXiv/title + near-title token Jaccard duplicate detection."""
    doi_owner: dict[str, str] = {}
    pmid_owner: dict[str, str] = {}
    arxiv_owner: dict[str, str] = {}
    tkey_owner: dict[str, str] = {}
    tok_bank: list[tuple[str, set[str], str, list[str], int | None]] = []
    dup_groups: list[dict[str, Any]] = []

    for rec in records:
        rid = rec["record_id"]
        doi = _norm_doi(rec.get("doi"))
        pmid = str(rec.get("pmid") or "").strip().lower()
        arxiv = str(rec.get("arxiv_id") or "").strip().lower()
        tkey = _norm_title_key(rec.get("title"))
        ttoks = _norm_title_tokens(rec.get("title"))
        tnums = extract_numeric_tokens(str(rec.get("title") or ""))
        yr = rec.get("year")

        dup_of, reason, sim = "", "", 0.0
        if doi and doi in doi_owner and doi_owner[doi] != rid:
            dup_of, reason, sim = doi_owner[doi], f"exact_doi:{doi}", 1.0
        elif pmid and pmid in pmid_owner and pmid_owner[pmid] != rid:
            dup_of, reason, sim = pmid_owner[pmid], f"exact_pmid:{pmid}", 1.0
        elif arxiv and arxiv in arxiv_owner and arxiv_owner[arxiv] != rid:
            dup_of, reason, sim = arxiv_owner[arxiv], f"exact_arxiv:{arxiv}", 1.0
        elif len(tkey) >= 16 and tkey in tkey_owner and tkey_owner[tkey] != rid:
            dup_of, reason, sim = tkey_owner[tkey], "exact_normalized_title", 1.0
        elif len(ttoks) >= 4:
            for prev_id, prev_toks, prev_key, prev_nums, prev_yr in tok_bank:
                if prev_id == rid:
                    continue
                if yr and prev_yr and abs(yr - prev_yr) > 1:
                    continue
                if tnums != prev_nums:
                    continue
                inter = len(ttoks & prev_toks)
                union = len(ttoks | prev_toks)
                jac = inter / union if union else 0.0
                seq = difflib.SequenceMatcher(None, tkey, prev_key).ratio() if (len(tkey) >= 18 and len(prev_key) >= 18) else 0.0
                if jac >= 0.85 or seq >= 0.93:
                    best_s = max(jac, seq)
                    kind = "near_title_jaccard" if jac >= 0.85 else "near_title_seq"
                    dup_of, reason, sim = prev_id, f"{kind}:{best_s:.2f}", best_s
                    break

        rec["is_duplicate_candidate"] = bool(dup_of)
        rec["duplicate_of"] = dup_of or None
        rec["duplicate_reason"] = reason or None
        if dup_of:
            dup_groups.append({"record_id": rid, "canonical_id": dup_of, "reason": reason, "similarity": round(sim, 3)})
        else:
            if doi:
                doi_owner[doi] = rid
            if pmid:
                pmid_owner[pmid] = rid
            if arxiv:
                arxiv_owner[arxiv] = rid
            if len(tkey) >= 16:
                tkey_owner[tkey] = rid
            if len(ttoks) >= 4:
                tok_bank.append((rid, ttoks, tkey, tnums, yr))
    return dup_groups


def _split_markdown_paragraphs(text: str, prefix: str) -> list[dict[str, str]]:
    segs: list[dict[str, str]] = []
    cur_sec = "ROOT"
    lines = text.splitlines()
    buf: list[str] = []
    buf_start = 1
    p_num = 0

    def flush(end_line: int) -> None:
        nonlocal p_num, buf
        joined = "\n".join(buf).strip()
        if joined:
            p_num += 1
            segs.append({
                "paragraph_id": f"{prefix}:P{p_num:03d}",
                "section": cur_sec,
                "lines": f"L{buf_start}-L{end_line}",
                "text": joined,
            })
        buf = []

    for idx, line in enumerate(lines, start=1):
        hm = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
        if hm:
            flush(idx - 1)
            cur_sec = hm.group(2).strip()[:80]
            p_num += 1
            segs.append({
                "paragraph_id": f"{prefix}:H{p_num:03d}",
                "section": cur_sec,
                "lines": f"L{idx}-L{idx}",
                "text": line.strip(),
            })
            buf_start = idx + 1
        elif not line.strip():
            flush(idx - 1)
            buf_start = idx + 1
        else:
            if not buf:
                buf_start = idx
            buf.append(line)
    flush(len(lines))
    return segs


def _scan_input_files(input_dir: pathlib.Path, extra_materials: list[str]) -> list[pathlib.Path]:
    found: dict[str, pathlib.Path] = {}
    if input_dir.is_dir():
        root_depth = len(input_dir.resolve().parts)
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            if len(p.resolve().parts) - root_depth > 4:
                continue
            if p.name.lower() in SKIP_NAMES:
                continue
            found[str(p.resolve())] = p
    for em in extra_materials:
        ep = pathlib.Path(em)
        if ep.is_file():
            found[str(ep.resolve())] = ep
    return sorted(found.values(), key=lambda x: str(x).lower())


# ---------------------------------------------------------------------------
# Pure Python Boolean Query Parser & Local Corpus Dry-Run Evaluator (no eval)
# ---------------------------------------------------------------------------

_Q_TOK_RE = re.compile(
    r'\s*(?:(\()|(\))|([A-Za-z]+):"([^"]*)"|"([^"]*)"|([A-Za-z]+):([^\s()]+)|([^\s()]+))'
)


def _tokenize_boolean_query(query: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Return list of (kind, field, value) tokens and syntax errors."""
    tokens: list[tuple[str, str, str]] = []
    errors: list[str] = []
    if query.count('"') % 2 != 0:
        errors.append("Unbalanced double quotes in boolean query")
        return tokens, errors
    pos = 0
    n = len(query)
    while pos < n:
        if query[pos].isspace():
            pos += 1
            continue
        m = _Q_TOK_RE.match(query, pos)
        if not m:
            errors.append(f"Unexpected character near index {pos}: {query[pos:pos+15]!r}")
            break
        pos = m.end()
        lp, rp, f_ph, v_ph, plain_ph, f_wd, v_wd, plain_wd = m.groups()
        if lp:
            tokens.append(("LP", "", "("))
        elif rp:
            tokens.append(("RP", "", ")"))
        elif f_ph is not None:
            tokens.append(("PHRASE", f_ph.lower(), v_ph))
        elif plain_ph is not None:
            tokens.append(("PHRASE", "any", plain_ph))
        elif f_wd is not None:
            tokens.append(("TERM", f_wd.lower(), v_wd))
        elif plain_wd is not None:
            # Strip PubMed/WoS trailing field tags like [tiab], [MeSH], [Title/Abstract]
            bracket = re.match(r"^(.+?)\[([A-Za-z/ -]+)\]$", plain_wd)
            if bracket:
                tag_l = bracket.group(2).lower()
                fld = "ti" if tag_l in ("ti", "title") else ("ab" if tag_l in ("ab", "abstract") else "any")
                tokens.append(("TERM", fld, bracket.group(1)))
                continue
            up = plain_wd.upper()
            if up in ("AND", "OR", "NOT"):
                tokens.append((up, "", up))
            else:
                tokens.append(("TERM", "any", plain_wd))
    # Remove standalone PubMed field tag after phrase e.g. "machine learning"[tiab]
    cleaned: list[tuple[str, str, str]] = []
    for tok in tokens:
        if tok[0] == "TERM" and re.fullmatch(r"\[[A-Za-z/ -]+\]", tok[2]) and cleaned and cleaned[-1][0] in ("PHRASE", "TERM"):
            tag_l = tok[2][1:-1].lower()
            fld = "ti" if tag_l in ("ti", "title") else ("ab" if tag_l in ("ab", "abstract") else "any")
            prev = cleaned[-1]
            cleaned[-1] = (prev[0], fld, prev[2])
        else:
            cleaned.append(tok)
    return cleaned, errors


class _BoolParser:
    def __init__(self, tokens: list[tuple[str, str, str]]):
        self.tokens = tokens
        self.i = 0

    def peek(self) -> tuple[str, str, str] | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def consume(self) -> tuple[str, str, str]:
        t = self.tokens[self.i]
        self.i += 1
        return t

    def parse(self) -> Any:
        if not self.tokens:
            raise ValueError("Empty boolean query")
        node = self.parse_or()
        if self.peek() is not None:
            raise ValueError(f"Unexpected trailing token: {self.peek()[2]!r}")
        return node

    def parse_or(self) -> Any:
        node = self.parse_and()
        while self.peek() and self.peek()[0] == "OR":
            self.consume()
            node = ("OR", node, self.parse_and())
        return node

    def parse_and(self) -> Any:
        node = self.parse_not()
        while self.peek() and self.peek()[0] in ("AND", "NOT", "LP", "PHRASE", "TERM"):
            if self.peek()[0] == "AND":
                self.consume()
            node = ("AND", node, self.parse_not())
        return node

    def parse_not(self) -> Any:
        if self.peek() and self.peek()[0] == "NOT":
            self.consume()
            return ("NOT", self.parse_not())
        return self.parse_atom()

    def parse_atom(self) -> Any:
        tok = self.peek()
        if tok is None:
            raise ValueError("Unexpected end of query (dangling operator)")
        if tok[0] == "LP":
            self.consume()
            if self.peek() and self.peek()[0] == "RP":
                raise ValueError("Empty parentheses '()' in query")
            inner = self.parse_or()
            if not self.peek() or self.peek()[0] != "RP":
                raise ValueError("Missing closing parenthesis ')'")
            self.consume()
            return inner
        if tok[0] in ("PHRASE", "TERM"):
            self.consume()
            return tok
        raise ValueError(f"Unexpected operator token: {tok[2]!r}")


def _match_atom(kind: str, field: str, value: str, rec: dict[str, Any]) -> bool:
    if field in ("yr", "year", "py", "dp"):
        ry = rec.get("year")
        if ry is None:
            return False
        rm = re.fullmatch(r"(\d{4})\s*[-:]\s*(\d{4})", value)
        if rm:
            return int(rm.group(1)) <= ry <= int(rm.group(2))
        if value.startswith(">=") and value[2:].isdigit():
            return ry >= int(value[2:])
        if value.startswith("<=") and value[2:].isdigit():
            return ry <= int(value[2:])
        if value.isdigit():
            return ry == int(value)
        return False

    f_map = {
        "ti": rec.get("title", ""),
        "title": rec.get("title", ""),
        "ab": rec.get("abstract", ""),
        "abstract": rec.get("abstract", ""),
        "tiab": f"{rec.get('title', '')} {rec.get('abstract', '')}",
        "kw": rec.get("keywords", ""),
        "keyword": rec.get("keywords", ""),
        "au": rec.get("authors", ""),
        "author": rec.get("authors", ""),
        "la": rec.get("language", ""),
    }
    hay = str(f_map.get(field) if field in f_map else " ".join([
        str(rec.get("title", "")),
        str(rec.get("abstract", "")),
        str(rec.get("keywords", "")),
        str(rec.get("body_excerpt", "")),
        str(rec.get("study_type", "")),
        str(rec.get("authors", "")),
    ])).lower()
    val_l = value.lower().strip()
    if not val_l:
        return False
    if kind == "PHRASE":
        if "*" in val_l:
            pat = re.escape(val_l).replace(r"\*", r"[a-z0-9\u4e00-\u9fff]*")
            return bool(re.search(pat, hay))
        return val_l in hay
    if val_l.endswith("*") and len(val_l) >= 2:
        stem = re.escape(val_l[:-1])
        return bool(re.search(rf"(?<![a-z0-9]){stem}[a-z0-9_-]*", hay))
    if re.search(r"[\u4e00-\u9fff]", val_l):
        return val_l in hay
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(val_l)}(?![a-z0-9])", hay))


def _eval_bool_ast(node: Any, rec: dict[str, Any]) -> bool:
    op = node[0]
    if op == "OR":
        return _eval_bool_ast(node[1], rec) or _eval_bool_ast(node[2], rec)
    if op == "AND":
        return _eval_bool_ast(node[1], rec) and _eval_bool_ast(node[2], rec)
    if op == "NOT":
        return not _eval_bool_ast(node[1], rec)
    return _match_atom(node[0], node[1], node[2], rec)


def evaluate_boolean_query(query: str, corpus: list[dict[str, Any]]) -> dict[str, Any]:
    toks, errs = _tokenize_boolean_query(query)
    if errs:
        return {"valid_syntax": False, "error": "; ".join(errs), "local_hit_count": 0, "local_hit_ids": []}
    try:
        tree = _BoolParser(toks).parse()
    except ValueError as exc:
        return {"valid_syntax": False, "error": str(exc), "local_hit_count": 0, "local_hit_ids": []}
    hits = [r["record_id"] for r in corpus if _eval_bool_ast(tree, r)]
    return {"valid_syntax": True, "error": None, "local_hit_count": len(hits), "local_hit_ids": hits}


def compute_cohens_kappa(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """Compute exact multi-class Cohen's kappa and percent agreement."""
    n = len(pairs)
    if n == 0:
        return {"n_dual": 0, "percent_agreement": None, "kappa": None, "disagreements": 0}
    agree = sum(1 for a, b in pairs if a == b)
    p_o = agree / n
    labels = sorted({x for pair in pairs for x in pair})
    c1 = Counter(a for a, _ in pairs)
    c2 = Counter(b for _, b in pairs)
    p_e = sum((c1[l] / n) * (c2[l] / n) for l in labels)
    kappa = 1.0 if abs(1.0 - p_e) < 1e-12 else (p_o - p_e) / (1.0 - p_e)
    return {
        "n_dual": n,
        "percent_agreement": round(p_o * 100.0, 2),
        "kappa": round(kappa, 4),
        "disagreements": n - agree,
    }


def _check_unit_and_subject_drift(claim_text: str, evidence_quote: str) -> list[str]:
    """Detect preserved-number with swapped unit (e.g., 15 mg/L vs 15 ug/L)."""
    issues: list[str] = []
    if not claim_text or not evidence_quote:
        return issues
    q_units: dict[str, set[str]] = defaultdict(set)
    for num, unit in UNIT_PAT.findall(evidence_quote):
        q_units[num].add(unit.replace("μ", "u").lower())
    for num, unit in UNIT_PAT.findall(claim_text):
        nu = unit.replace("μ", "u").lower()
        if num in q_units and nu not in q_units[num]:
            issues.append(f"number {num} carries unit '{unit}' in claim vs {sorted(q_units[num])} in quote")
    return issues


# ---------------------------------------------------------------------------
# Subcommand: init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj: dict[str, Any] = {}
    runtime_issues: list[str] = []
    if case_path.is_file():
        try:
            loaded = read_json_strict(case_path)
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception as exc:
            runtime_issues.append(f"case.json strict parse error: {exc}")
    else:
        runtime_issues.append(f"Missing case file: {case_path}")

    case_id = case_obj.get("case_id", "UNKNOWN_CASE")
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)

    files = _scan_input_files(input_dir, args.material or [])
    inventory: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    records_by_key: dict[str, dict[str, Any]] = {}
    raw_records: list[dict[str, Any]] = []
    seen_record_ids: set[str] = set()

    def add_record(rec: dict[str, Any]) -> None:
        base_id = rec["record_id"] or f"REC-{len(raw_records)+1:03d}"
        rid = base_id
        suffix = 2
        while rid in seen_record_ids:
            rid = f"{base_id}#{suffix}"
            suffix += 1
        rec["record_id"] = rid
        seen_record_ids.add(rid)
        raw_records.append(rec)

    # First check embedded records directly inside case.json
    if case_obj:
        for rec in _extract_records_from_json(case_obj, "case.json"):
            add_record(rec)

    for fp in files:
        rel = _safe_rel(fp, input_dir)
        ext = fp.suffix.lower()
        size = fp.stat().st_size
        digest = sha256_file(fp)
        entry = {"file": rel, "ext": ext, "bytes": size, "sha256": digest, "status": "indexed", "paragraphs": 0}
        if size == 0:
            entry["status"] = "empty_file"
            runtime_issues.append(f"Empty input file: {rel}")
            inventory.append(entry)
            continue

        if fp.resolve() == case_path.resolve():
            entry["role"] = "case_descriptor"
            inventory.append(entry)
            continue

        sid = pathlib.Path(rel).stem
        file_paras: list[dict[str, Any]] = []

        if ext in (".md", ".txt", ".yaml", ".yml", ".html", ".htm"):
            txt = fp.read_text(encoding="utf-8", errors="replace")
            if ext in (".html", ".htm"):
                txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", txt, flags=re.I | re.S)
                txt = re.sub(r"<[^>]+>", "\n", txt)
            for seg in _split_markdown_paragraphs(txt, sid):
                file_paras.append({"source_id": sid, "file": rel, **seg})
            # Extract structured records from Markdown tables or headed record lists
            if rel.lower() != "task.md":
                md_recs = _extract_records_from_markdown(txt, rel)
                if md_recs:
                    for rec in md_recs:
                        add_record(rec)
                        file_paras.append({
                            "source_id": rec["record_id"], "file": rel,
                            "paragraph_id": f"{rec['record_id']}:META",
                            "section": "record", "lines": "md_record",
                            "text": f"{rec['title']} | {rec['abstract']}"[:4000],
                        })
                elif len(txt) >= 250:
                    first_h = next((s["text"].lstrip("# ").strip() for s in file_paras if ":H" in s["paragraph_id"]), sid)
                    dm = re.search(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", txt)
                    ym = _parse_year(txt[:600])
                    records_by_key[rel] = {
                        "record_id": sid,
                        "source_id": sid,
                        "title": first_h[:180],
                        "authors": "",
                        "year": ym,
                        "doi": _norm_doi(dm.group(1)) if dm else "",
                        "pmid": "",
                        "arxiv_id": "",
                        "journal": "",
                        "abstract": txt[:900].replace("\n", " "),
                        "keywords": "",
                        "study_type": "",
                        "language": "zh" if len(re.findall(r"[\u4e00-\u9fff]", txt[:400])) > 30 else "en",
                        "database": rel,
                        "url": "",
                        "local_file": rel,
                        "full_text_available": len(txt) >= 900,
                        "origin_file": rel,
                        "body_excerpt": txt[:2000],
                    }
        elif ext == ".json":
            try:
                jdata = read_json_strict(fp)
                extracted = _extract_records_from_json(jdata, rel)
                for rec in extracted:
                    add_record(rec)
                jtxt = json.dumps(jdata, ensure_ascii=False, indent=2)
                for i, chunk in enumerate(re.split(r"\n\s*\n", jtxt[:120000]), start=1):
                    c = chunk.strip()
                    if c:
                        file_paras.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:J{i:03d}", "section": "json", "lines": f"B{i}", "text": c[:4000]})
                # Also index each record's title+abstract verbatim for crisp quote matching
                for rec in extracted:
                    blob = " | ".join(x for x in (rec["title"], rec["abstract"], rec.get("body_excerpt", "")) if x)
                    if blob:
                        file_paras.append({
                            "source_id": rec["record_id"],
                            "file": rel,
                            "paragraph_id": f"{rec['record_id']}:META",
                            "section": "record",
                            "lines": "record",
                            "text": blob[:4000],
                        })
            except Exception as exc:
                entry["status"] = f"json_error:{exc}"
                runtime_issues.append(f"JSON parse error in {rel}: {exc}")
        elif ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            try:
                txt = fp.read_text(encoding="utf-8-sig", errors="replace")
                reader = csv.DictReader(io.StringIO(txt), delimiter=delim)
                for r_i, row in enumerate(reader, start=1):
                    rec = _coerce_record_dict(row, rel, r_i)
                    if rec and (rec["title"] or rec["doi"] or rec["abstract"]):
                        add_record(rec)
                        file_paras.append({
                            "source_id": rec["record_id"],
                            "file": rel,
                            "paragraph_id": f"{sid}:R{r_i:03d}",
                            "section": "table_row",
                            "lines": f"row{r_i+1}",
                            "text": " | ".join(f"{k}={v}" for k, v in row.items() if v is not None and str(v).strip()),
                        })
                    else:
                        file_paras.append({
                            "source_id": sid,
                            "file": rel,
                            "paragraph_id": f"{sid}:R{r_i:03d}",
                            "section": "table_row",
                            "lines": f"row{r_i+1}",
                            "text": " | ".join(f"{k}={v}" for k, v in row.items() if v is not None and str(v).strip()),
                        })
            except Exception as exc:
                entry["status"] = f"csv_error:{exc}"
                runtime_issues.append(f"CSV parse error in {rel}: {exc}")
        elif ext == ".bib":
            txt = fp.read_text(encoding="utf-8", errors="replace")
            for rec in _parse_bibtex(txt, rel):
                add_record(rec)
                file_paras.append({
                    "source_id": rec["record_id"],
                    "file": rel,
                    "paragraph_id": f"{rec['record_id']}:BIB",
                    "section": "bibtex",
                    "lines": "entry",
                    "text": f"{rec['title']} | {rec['authors']} ({rec['year']}) | {rec['abstract']}",
                })
        elif ext == ".ris":
            txt = fp.read_text(encoding="utf-8", errors="replace")
            for rec in _parse_ris(txt, rel):
                add_record(rec)
                file_paras.append({
                    "source_id": rec["record_id"],
                    "file": rel,
                    "paragraph_id": f"{rec['record_id']}:RIS",
                    "section": "ris",
                    "lines": "entry",
                    "text": f"{rec['title']} | {rec['authors']} ({rec['year']}) | {rec['abstract']}",
                })
        elif ext == ".xml":
            segs, meta = _read_jats_or_xml(fp)
            for pid, ptxt in segs:
                file_paras.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:{pid}", "section": "xml", "lines": pid, "text": ptxt})
            if meta:
                records_by_key[rel] = {
                    "record_id": sid,
                    "source_id": sid,
                    "pmid": "",
                    "arxiv_id": "",
                    "journal": "",
                    "keywords": "",
                    "study_type": "",
                    "language": "",
                    "database": rel,
                    "url": "",
                    "local_file": rel,
                    "origin_file": rel,
                    "body_excerpt": " ".join(p["text"] for p in file_paras[:6])[:2000],
                    **meta,
                }
        elif ext == ".pdf":
            segs, err = _read_pdf_pages(fp)
            if err:
                entry["status"] = err
                runtime_issues.append(f"{rel}: {err}")
            for pid, ptxt in segs:
                file_paras.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:{pid}", "section": "pdf", "lines": pid, "text": ptxt})
            if segs:
                head = segs[0][1]
                records_by_key[rel] = {
                    "record_id": sid,
                    "source_id": sid,
                    "title": head[:160],
                    "authors": "",
                    "year": _parse_year(head),
                    "doi": "",
                    "pmid": "",
                    "arxiv_id": "",
                    "journal": "",
                    "abstract": " ".join(t for _, t in segs[:2])[:800],
                    "keywords": "",
                    "study_type": "",
                    "language": "",
                    "database": rel,
                    "url": "",
                    "local_file": rel,
                    "full_text_available": True,
                    "origin_file": rel,
                    "body_excerpt": " ".join(t for _, t in segs[:5])[:2000],
                }
        elif ext == ".docx":
            segs = _read_docx_paragraphs(fp)
            for pid, ptxt in segs:
                file_paras.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:{pid}", "section": "docx", "lines": pid, "text": ptxt})
        else:
            entry["status"] = "binary_or_unindexed"

        entry["paragraphs"] = len(file_paras)
        paragraphs.extend(file_paras)
        inventory.append(entry)

    # Link loose per-file papers if no structured bibliography table was found,
    # or check if a structured record's local_file actually exists on disk.
    rel_set = {e["file"] for e in inventory}
    if not raw_records and records_by_key:
        for rec in records_by_key.values():
            add_record(rec)
    else:
        for rec in raw_records:
            lf = str(rec.get("local_file") or "").strip().lstrip("./")
            if lf and any(r == lf or r.endswith("/" + lf) or r.endswith(lf) for r in rel_set):
                rec["full_text_available"] = True

    dup_groups = _detect_duplicates(raw_records)
    years = [r["year"] for r in raw_records if r.get("year")]
    yr_span = f"{min(years)}-{max(years)}" if years else "unknown"
    ft_avail = sum(1 for r in raw_records if r.get("full_text_available"))
    scenario = "prospective_protocol" if len(raw_records) == 0 else (
        "corpus_screening" if ft_avail > 0 else "title_abstract_or_bounded_corpus"
    )

    material_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "scenario_hint": scenario,
        "inventory": inventory,
        "records": raw_records,
        "duplicate_candidates": dup_groups,
        "paragraphs": paragraphs,
        "runtime_issues": runtime_issues,
    }
    write_json_lf(work_dir / "material-index.json", material_index)
    write_json_lf(work_dir / "contract-summary.json", {
        "case_id": case_id,
        "contract_keys": list((contract.get("properties") or contract).keys()) if isinstance(contract, dict) else [],
        "status_enum": status_enum,
        "additionalProperties": contract.get("additionalProperties") if isinstance(contract, dict) else None,
        "scenario_hint": scenario,
    })

    # Compact case-brief.md
    brief_lines = [
        f"# Case Brief — `{case_id}`",
        "",
        f"- **Scenario hint**: `{scenario}` | **Indexed files**: {len(inventory)} | **Paragraphs**: {len(paragraphs)}",
        f"- **Records parsed**: {len(raw_records)} | **Exact/near duplicate candidates**: {len(dup_groups)} | **Full-text available**: {ft_avail}/{len(raw_records)} | **Year span**: {yr_span}",
        f"- **Contract keys**: `{', '.join(list((contract.get('properties') or contract).keys())[:20])}`",
        f"- **Status enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
        "",
        "## Input Files (SHA-256 head)",
    ]
    for e in inventory[:30]:
        brief_lines.append(f"- `{e['file']}` ({e['bytes']} B, sha `{e['sha256'][:10]}`, {e['paragraphs']} paras, `{e['status']}`)")
    if raw_records:
        brief_lines.extend(["", "## Parsed Records Preview", "| record_id | year | doi | ft | dup_of | title |", "|---|---:|---|:---:|---|---|"])
        for r in raw_records[:40]:
            t_snip = str(r.get("title") or "").replace("|", "/")[:110]
            brief_lines.append(
                f"| `{r['record_id']}` | {r.get('year') or '-'} | `{r.get('doi') or '-'}` | {'Y' if r.get('full_text_available') else 'N'} | `{r.get('duplicate_of') or '-'}` | {t_snip} |"
            )
        if len(raw_records) > 40:
            brief_lines.append(f"_... {len(raw_records) - 40} more records in `material-index.json`._")
    if dup_groups:
        brief_lines.extend(["", "## Auto-Detected Duplicate Candidates"])
        for dg in dup_groups[:20]:
            brief_lines.append(f"- `{dg['record_id']}` -> canonical `{dg['canonical_id']}` ({dg['reason']})")
    if runtime_issues:
        brief_lines.extend(["", "## Runtime Issues / Warnings"])
        for ri in runtime_issues:
            brief_lines.append(f"- {ri}")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief_lines))

    # Full-context corpus-digest.md so DeepSeek Harness reads all abstracts & key locators in 1 turn
    digest_lines = [f"# Full Corpus Digest — `{case_id}` ({len(raw_records)} records)", ""]
    if raw_records:
        for r in raw_records[:40]:
            digest_lines.append(f"## `{r['record_id']}` — {r.get('title') or '(untitled)'}")
            digest_lines.append(
                f"- **Meta**: year=`{r.get('year') or '-'}` | authors=`{r.get('authors') or '-'}` | doi=`{r.get('doi') or '-'}` | db=`{r.get('database') or '-'}` | type=`{r.get('study_type') or '-'}` | ft=`{r.get('full_text_available')}` | dup_of=`{r.get('duplicate_of') or 'none'}` | origin=`{r.get('origin_file')}`"
            )
            ab = str(r.get("abstract") or "").strip()
            if ab:
                digest_lines.append(f"- **Abstract**: {ab[:900]}")
            be = str(r.get("body_excerpt") or "").strip()
            if be and be[:120] != ab[:120]:
                digest_lines.append(f"- **Body excerpt**: {be[:600].replace(chr(10), ' ')}")
            digest_lines.append("")
    else:
        digest_lines.append("_No tabular/structured bibliographic records parsed; inspect indexed paragraphs below._\n")
        for p in paragraphs[:25]:
            digest_lines.append(f"- `{p['paragraph_id']}` (`{p['file']}`): {p['text'][:320].replace(chr(10), ' ')}")
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest_lines))

    # Compact pre-filled starter spec (reduces Agent JSON authoring token burn by ~45%)
    starter_records = []
    for r in raw_records:
        is_dup = bool(r.get("is_duplicate_candidate"))
        starter_records.append({
            "record_id": r["record_id"],
            "source_id": r.get("source_id") or r["record_id"],
            "title": r.get("title", ""),
            "year": r.get("year"),
            "doi": r.get("doi", ""),
            "database": r.get("database", ""),
            "ta_decision": "duplicate" if is_dup else "include",
            "duplicate_of": r.get("duplicate_of"),
            "ta_clause_ids": [],
            "ta_reason_code": "DUP" if is_dup else "",
            "ta_reason": r.get("duplicate_reason") or "",
            "ft_available": bool(r.get("full_text_available")),
            "ft_decision": "not_applicable" if is_dup else ("include" if r.get("full_text_available") else "not_retrieved"),
            "ft_clause_ids": [],
            "ft_reason_code": "" if (is_dup or r.get("full_text_available")) else "NO_FT",
            "ft_reason": "" if (is_dup or r.get("full_text_available")) else "Full text not supplied in local case materials",
            "evidence_locator": f"{r['origin_file']}",
        })

    starter = {
        "case_id": case_id,
        "status": "answered",
        "protocol_version": "1.0.0",
        "review_mode": scenario,
        "research_question": {
            "raw_question": str(case_obj.get("task_instruction") or case_obj.get("question") or ""),
            "framework": "PICO",
            "elements": {"P": "", "I": "", "C": "", "O": "", "S": ""},
            "scope_boundaries": [
                "Bounded strictly to the fixed local case materials; neither global literature completeness nor absolute novelty is claimed.",
                "External online database queries are prospective reproducible protocols unless actual export records are supplied.",
            ],
        },
        "search_strategy": {
            "search_date": "prospective / per-source cutoff",
            "time_window": yr_span,
            "languages": ["en", "zh"],
            "databases": [],
            "concept_blocks": [],
            "queries": [],
        },
        "eligibility_criteria": {
            "version": "1.0.0",
            "priority_order_note": "Evaluate EC clauses before IC confirmation; tie-break by lowest priority number.",
            "inclusion": [
                {"id": "IC1", "domain": "topic", "priority": 1, "rule": "Addresses core research question"}
            ],
            "exclusion": [
                {"id": "EC1", "domain": "topic", "priority": 1, "rule": "Out of scope / unrelated domain"}
            ],
            "amendments": [],
        },
        "screening": {
            "other_removed_before_screening": 0,
            "other_removed_reason": "",
            "records": starter_records,
        },
        "quality_appraisal": {
            "tool_name": "Domain-Adapted Empirical Quality Rubric",
            "tool_rationale": "",
            "domains": ["study_design", "sampling_or_data", "measurement_validity", "analysis_reporting", "bias_or_confounding"],
            "studies": [],
        },
        "evidence_matrix": [],
        "claims": [],
        "conflict_matrix": [],
        "research_gaps": [],
        "uncertainties": {
            "source_gap": [],
            "human_confirmation_needed": [],
            "runtime_blocked": list(runtime_issues),
        },
        "change_log": [
            {"version": "1.0.0", "stage": "init", "action": f"Indexed {len(inventory)} files and {len(raw_records)} records ({len(dup_groups)} duplicate candidates)."}
        ],
    }
    write_json_lf(work_dir / "review-spec.starter.json", starter)

    # Non-overwriting honest early partial checkpoint
    ckpt_payload = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early checkpoint after indexing {len(inventory)} input files and {len(raw_records)} candidate records; full synthesis pending.",
        "result": {
            "stage": "init_checkpoint",
            "files_indexed": len(inventory),
            "records_parsed": len(raw_records),
            "duplicate_candidates": len(dup_groups),
            "answer_markdown": "",
            "artifacts": [],
            "change_log": starter["change_log"],
        },
        "sources": [{"source_id": e["file"], "sha256": e["sha256"]} for e in inventory[:30]],
        "uncertainties": {
            "source_gap": ["Full screening, appraisal, and synthesis not yet finalized."],
            "human_confirmation_needed": [],
            "runtime_blocked": list(runtime_issues),
        },
        "change_log": starter["change_log"],
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)

    print(f"=== systematic-literature-review init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | scenario={scenario} | files={len(inventory)} | paras={len(paragraphs)}")
    print(f"records={len(raw_records)} | dup_candidates={len(dup_groups)} | ft_avail={ft_avail}/{len(raw_records)} | years={yr_span}")
    print(f"status_enum={status_enum or 'default'} | checkpoint_written={ckpt_written}")
    if dup_groups:
        print("duplicates: " + ", ".join(f"{d['record_id']}->{d['canonical_id']}" for d in dup_groups[:6]))
    if runtime_issues:
        print(f"runtime_issues ({len(runtime_issues)}): " + "; ".join(runtime_issues[:4]))
    print(f"wrote: {work_dir / 'case-brief.md'}")
    print(f"wrote: {work_dir / 'corpus-digest.md'}")
    print(f"wrote: {work_dir / 'review-spec.starter.json'}")
    print(f"wrote: {work_dir / 'material-index.json'}")
    return 0


def _normalize_screening_records(screening: dict[str, Any]) -> None:
    """Accept compact shorthand fields (decision/stage/clauses/reason) and normalize in place."""
    for r in (screening.get("records") or []):
        if not isinstance(r, dict):
            continue
        if not r.get("ta_decision") and r.get("decision"):
            d = str(r["decision"]).strip().lower()
            st = str(r.get("stage") or "").strip().lower()
            clauses = list(r.get("clauses") or r.get("clause_ids") or [])
            reason = str(r.get("reason") or "")
            if d in ("duplicate", "removed_other"):
                r["ta_decision"] = d
                r.setdefault("ft_decision", "not_applicable")
                r.setdefault("ta_reason", reason)
            elif d == "not_retrieved":
                r["ta_decision"] = "include"
                r["ft_available"] = False
                r["ft_decision"] = "not_retrieved"
                r.setdefault("ft_reason", reason or "Full text unavailable")
            elif d == "exclude" and st in ("ft", "full_text", "full-text"):
                r["ta_decision"] = "include"
                r["ft_decision"] = "exclude"
                r.setdefault("ft_clause_ids", clauses)
                r.setdefault("ft_reason", reason)
            elif d == "exclude":
                r["ta_decision"] = "exclude"
                r.setdefault("ta_clause_ids", clauses)
                r.setdefault("ta_reason", reason)
                r.setdefault("ft_decision", "not_applicable")
            elif d == "include":
                r["ta_decision"] = "include"
                r.setdefault("ft_decision", "include")
        if r.get("ta_decision") and r.get("clauses") and not r.get("ta_clause_ids") and r["ta_decision"] == "exclude":
            r["ta_clause_ids"] = list(r["clauses"])
        if r.get("ft_decision") and r.get("clauses") and not r.get("ft_clause_ids") and r["ft_decision"] == "exclude":
            r["ft_clause_ids"] = list(r["clauses"])


# ---------------------------------------------------------------------------
# Subcommand: build
# ---------------------------------------------------------------------------

def _align_quote_against_index(
    quote: str,
    source_id: str,
    location: str,
    paras_by_source: dict[str, list[dict[str, Any]]],
    para_by_id: dict[str, dict[str, Any]],
    all_paras: list[dict[str, Any]],
) -> dict[str, Any]:
    if not quote or not quote.strip():
        return {"matched": False, "level": None, "snapped_quote": None, "suggested_paragraph_id": None}
    q = quote.strip()
    # 1) Exact target paragraph first
    if location in para_by_id:
        res = snap_quote_5level(q, para_by_id[location]["text"])
        if res["matched"]:
            return {**res, "suggested_paragraph_id": None}
    # 2) Same source_id paragraphs
    for p in paras_by_source.get(source_id, []):
        res = snap_quote_5level(q, p["text"])
        if res["matched"]:
            sug = p["paragraph_id"] if (location and p["paragraph_id"] != location) else None
            return {**res, "suggested_paragraph_id": sug}
    # 3) All indexed paragraphs fallback (detect swapped source_id / paragraph_id!)
    for p in all_paras:
        res = snap_quote_5level(q, p["text"])
        if res["matched"]:
            return {**res, "suggested_paragraph_id": f"{p['source_id']}::{p['paragraph_id']}"}
    return {"matched": False, "level": None, "snapped_quote": None, "suggested_paragraph_id": None}


def _recompute_prisma(screening: dict[str, Any]) -> dict[str, Any]:
    recs = screening.get("records") or []
    identified = len(recs)
    db_breakdown = Counter(str(r.get("database") or "unspecified") for r in recs)
    duplicates_removed = 0
    other_removed_recs = 0
    excluded_ta = 0
    ta_reasons: Counter[str] = Counter()
    not_retrieved = 0
    not_retrieved_reasons: Counter[str] = Counter()
    excluded_ft = 0
    ft_reasons: Counter[str] = Counter()
    included_ids: list[str] = []
    uncertain_ids: list[str] = []
    ta_pairs: list[tuple[str, str]] = []
    ft_pairs: list[tuple[str, str]] = []
    discrepancies: list[dict[str, Any]] = []

    for r in recs:
        rid = str(r.get("record_id") or "")
        ta = str(r.get("ta_decision") or "").strip().lower()
        ft = str(r.get("ft_decision") or "").strip().lower()
        r1_ta = str(r.get("ta_r1_decision") or "").strip().lower()
        r2_ta = str(r.get("ta_r2_decision") or "").strip().lower()
        if r1_ta and r2_ta and ta not in ("duplicate", "removed_other"):
            ta_pairs.append((r1_ta, r2_ta))
            if r1_ta != r2_ta:
                discrepancies.append({
                    "record_id": rid, "stage": "title_abstract",
                    "r1": r1_ta, "r2": r2_ta, "final": ta,
                    "resolved": bool(r.get("arbitration_note") or ta in ("include", "exclude")),
                    "note": r.get("arbitration_note", ""),
                })
        if ta == "duplicate":
            duplicates_removed += 1
            continue
        if ta == "removed_other":
            other_removed_recs += 1
            continue
        if ta == "exclude":
            excluded_ta += 1
            code = str(r.get("ta_reason_code") or (",".join(r.get("ta_clause_ids") or [])) or "UNSPECIFIED")
            ta_reasons[code] += 1
            continue
        if ta == "uncertain":
            uncertain_ids.append(rid)

        # Proceeded to retrieval / full-text stage
        r1_ft = str(r.get("ft_r1_decision") or "").strip().lower()
        r2_ft = str(r.get("ft_r2_decision") or "").strip().lower()
        if r1_ft and r2_ft and ft not in ("not_retrieved", "not_applicable"):
            ft_pairs.append((r1_ft, r2_ft))
            if r1_ft != r2_ft:
                discrepancies.append({
                    "record_id": rid, "stage": "full_text",
                    "r1": r1_ft, "r2": r2_ft, "final": ft,
                    "resolved": bool(r.get("arbitration_note") or ft in ("include", "exclude")),
                    "note": r.get("arbitration_note", ""),
                })

        if ft == "not_retrieved" or (r.get("ft_available") is False and ft not in ("include", "exclude")):
            not_retrieved += 1
            not_retrieved_reasons[str(r.get("ft_reason_code") or "NO_FT")] += 1
        elif ft == "exclude":
            excluded_ft += 1
            code = str(r.get("ft_reason_code") or (",".join(r.get("ft_clause_ids") or [])) or "UNSPECIFIED")
            ft_reasons[code] += 1
        elif ft == "include":
            included_ids.append(rid)
        else:
            # TA-only review or pending FT
            if ta == "include" and ft in ("", "not_applicable"):
                included_ids.append(rid)
            else:
                uncertain_ids.append(rid)

    extra_other = int(screening.get("other_removed_before_screening") or 0)
    other_removed = other_removed_recs + (extra_other if other_removed_recs == 0 else 0)
    if other_removed_recs == 0 and extra_other > 0:
        identified_total = identified + extra_other
    else:
        identified_total = identified

    screened = identified_total - duplicates_removed - other_removed
    sought = screened - excluded_ta
    assessed_ft = sought - not_retrieved
    included_n = len(included_ids)
    # Conservation check: assessed_ft == excluded_ft + included_n (+ any FT uncertain)
    ft_uncertain = assessed_ft - excluded_ft - included_n
    conserved = (
        screened >= 0
        and sought >= 0
        and assessed_ft >= 0
        and (screened == excluded_ta + sought)
        and (sought == not_retrieved + assessed_ft)
        and (assessed_ft == excluded_ft + included_n + max(0, ft_uncertain))
        and ft_uncertain == 0
    )

    return {
        "records_identified": identified_total,
        "identified_by_database": dict(sorted(db_breakdown.items())),
        "duplicate_records_removed": duplicates_removed,
        "other_removed_before_screening": other_removed,
        "records_screened": screened,
        "records_excluded_ta": excluded_ta,
        "ta_exclusion_reasons": dict(sorted(ta_reasons.items())),
        "reports_sought_retrieval": sought,
        "reports_not_retrieved": not_retrieved,
        "not_retrieved_reasons": dict(sorted(not_retrieved_reasons.items())),
        "reports_assessed_eligibility": assessed_ft,
        "reports_excluded_ft": excluded_ft,
        "ft_exclusion_reasons": dict(sorted(ft_reasons.items())),
        "studies_included": included_n,
        "included_record_ids": included_ids,
        "uncertain_record_ids": sorted(set(uncertain_ids)),
        "ft_unaccounted": ft_uncertain,
        "conservation_ok": conserved,
        "agreement_ta": compute_cohens_kappa(ta_pairs),
        "agreement_ft": compute_cohens_kappa(ft_pairs),
        "discrepancies": discrepancies,
    }


def _render_report_md(
    spec: dict[str, Any],
    prisma: dict[str, Any],
    query_evals: list[dict[str, Any]],
    rob_summary: dict[str, Any],
    val: dict[str, Any],
    answer_md: str,
) -> str:
    rq = spec.get("research_question") or {}
    crit = spec.get("eligibility_criteria") or {}
    lines = [
        f"# Systematic Literature Review Report — `{spec.get('case_id', '')}`",
        "",
        f"- **Protocol version**: `{spec.get('protocol_version', '1.0.0')}` | **Mode**: `{spec.get('review_mode', 'standard')}` | **Status**: `{spec.get('status', 'answered')}`",
        f"- **PRISMA conservation**: `{'PASS' if prisma['conservation_ok'] else 'CHECK'}` | **Warnings**: `{len(val['warnings'])}` | **Errors**: `{len(val['errors'])}`",
        "",
    ]
    if answer_md.strip():
        lines.extend(["## Executive Synthesis", "", answer_md.strip(), ""])

    lines.extend([
        "## 1. Research Question Decomposition",
        f"- **Framework**: `{rq.get('framework', 'PICO')}`",
        f"- **Question**: {rq.get('raw_question', '')}",
    ])
    for k, v in (rq.get("elements") or {}).items():
        if v:
            lines.append(f"  - **{k}**: {v}")
    for b in (rq.get("scope_boundaries") or []):
        lines.append(f"- **Boundary**: {b}")

    lines.extend(["", "## 2. Executable Search Strategy & Local Dry-Run Check"])
    ss = spec.get("search_strategy") or {}
    lines.append(f"- **Time window**: `{ss.get('time_window', 'unspecified')}` | **Languages**: `{', '.join(ss.get('languages') or []) or 'unspecified'}` | **Search date**: `{ss.get('search_date', 'unspecified')}`")
    if query_evals:
        lines.extend(["", "| database | syntax | local_hits | included_recall | query |", "|---|:---:|---:|---:|---|"])
        for qe in query_evals:
            rec_s = f"{qe['included_recall']*100:.1f}%" if qe.get("included_recall") is not None else "n/a"
            q_disp = str(qe.get("query") or "").replace("|", r"\|")[:90]
            lines.append(f"| {qe.get('database', '-')} | {'OK' if qe['valid_syntax'] else 'ERR'} | {qe['local_hit_count']} | {rec_s} | `{q_disp}` |")
        lines.append("\n_Note: `local_hits` reflects deterministic dry-run evaluation against the provided local corpus only, not unexecuted live online database totals._")

    lines.extend(["", f"## 3. Versioned Eligibility Criteria (v{crit.get('version', '1.0.0')})"])
    if crit.get("priority_order_note"):
        lines.append(f"- **Conflict/priority rule**: {crit['priority_order_note']}")
    lines.extend(["", "| id | type | priority | domain | rule |", "|---|---|---:|---|---|"])
    for c in (crit.get("inclusion") or []):
        lines.append(f"| `{c.get('id')}` | Include | {c.get('priority', '')} | {c.get('domain', '')} | {str(c.get('rule', '')).replace('|', '/')} |")
    for c in (crit.get("exclusion") or []):
        lines.append(f"| `{c.get('id')}` | Exclude | {c.get('priority', '')} | {c.get('domain', '')} | {str(c.get('rule', '')).replace('|', '/')} |")
    if crit.get("amendments"):
        lines.extend(["", "### Protocol Amendments Log"])
        for am in crit["amendments"]:
            lines.append(f"- `{am}`")

    lines.extend([
        "",
        "## 4. PRISMA 2020 Flow Diagram (Recomputed & Conservation-Checked)",
        "",
        "```mermaid",
        "flowchart TD",
        f'  ID["Records identified: n = {prisma["records_identified"]}"] --> SCR["Records screened (T/A): n = {prisma["records_screened"]}"]',
        f'  ID --> REM["Removed before screening: dup={prisma["duplicate_records_removed"]}, other={prisma["other_removed_before_screening"]}"]',
        f'  SCR --> EXTA["Excluded at T/A: n = {prisma["records_excluded_ta"]}"]',
        f'  SCR --> RET["Reports sought for retrieval: n = {prisma["reports_sought_retrieval"]}"]',
        f'  RET --> NRET["Reports not retrieved: n = {prisma["reports_not_retrieved"]}"]',
        f'  RET --> FT["Assessed for eligibility (FT): n = {prisma["reports_assessed_eligibility"]}"]',
        f'  FT --> EXFT["Excluded at FT: n = {prisma["reports_excluded_ft"]}"]',
        f'  FT --> INC["Studies included: n = {prisma["studies_included"]}"]',
        "```",
        "",
        f"- **T/A exclusion breakdown**: `{prisma['ta_exclusion_reasons'] or '{}'}`",
        f"- **FT exclusion breakdown**: `{prisma['ft_exclusion_reasons'] or '{}'}`",
        f"- **Dual-pass T/A agreement**: `{prisma['agreement_ta']}` | **FT agreement**: `{prisma['agreement_ft']}` | **Discrepancies**: `{len(prisma['discrepancies'])}`",
    ])

    qa = spec.get("quality_appraisal") or {}
    lines.extend([
        "",
        f"## 5. Quality / Risk-of-Bias Appraisal (`{qa.get('tool_name', 'unspecified')}`)",
        f"- **Tier distribution**: `{rob_summary.get('tier_counts', {})}` | **Appraised / Included**: `{rob_summary.get('appraised_included', 0)}/{prisma['studies_included']}`",
    ])
    if qa.get("tool_rationale"):
        lines.append(f"- **Tool rationale**: {qa['tool_rationale']}")

    conflicts = spec.get("conflict_matrix") or []
    lines.extend(["", f"## 6. Conflicting Evidence Matrix ({len(conflicts)} items)"])
    if conflicts:
        lines.extend(["| topic | side_a (sources) | side_b (sources) | heterogeneity / explanation |", "|---|---|---|---|"])
        for cf in conflicts:
            lines.append(
                f"| {str(cf.get('topic', '')).replace('|', '/')} | {str(cf.get('position_a', '')).replace('|', '/')} ({cf.get('sources_a', '')}) | {str(cf.get('position_b', '')).replace('|', '/')} ({cf.get('sources_b', '')}) | {str(cf.get('explanation', '')).replace('|', '/')} |"
            )
    else:
        lines.append("_No inter-study conflicts recorded (or insufficient comparable studies)._")

    gaps = spec.get("research_gaps") or []
    lines.extend(["", f"## 7. Research Gaps & Bounded Uncertainties ({len(gaps)} gaps)"])
    for g in gaps:
        lines.append(f"- {g if isinstance(g, str) else json.dumps(g, ensure_ascii=False)}")
    unc = spec.get("uncertainties") or {}
    for bucket in ("source_gap", "human_confirmation_needed", "runtime_blocked"):
        items = unc.get(bucket) or []
        if items:
            lines.append(f"- **`{bucket}`**: " + "; ".join(str(x) for x in items))

    lines.extend(["", "## 8. Deterministic Verification Scorecard"])
    for cname, cstat in (val.get("checks") or {}).items():
        lines.append(f"- `{cname}`: `{cstat}`")
    if val["warnings"]:
        lines.extend(["", "### Warnings"])
        for w in val["warnings"]:
            lines.append(f"- {w}")
    if val["errors"]:
        lines.extend(["", "### Errors"])
        for e in val["errors"]:
            lines.append(f"- {e}")
    return "\n".join(lines)


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec)
    case_path = pathlib.Path(args.case)
    index_path = pathlib.Path(args.index)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    m_index = read_json_strict(index_path) if index_path.is_file() else {"records": [], "paragraphs": [], "inventory": []}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else str(spec.get("answer_markdown") or "")

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}

    corpus = m_index.get("records") or []
    all_paras = m_index.get("paragraphs") or []
    para_by_id = {p["paragraph_id"]: p for p in all_paras if p.get("paragraph_id")}
    paras_by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in all_paras:
        paras_by_source[str(p.get("source_id") or "")].append(p)
        paras_by_source[str(p.get("file") or "")].append(p)

    # 1. PRISMA 2020 flow-count conservation (with compact shorthand normalization)
    screening = spec.get("screening") or {}
    _normalize_screening_records(screening)
    prisma = _recompute_prisma(screening)
    checks["prisma_conservation"] = "PASS" if prisma["conservation_ok"] else "WARN"
    if not prisma["conservation_ok"]:
        warnings.append(f"PRISMA flow count has unaccounted FT records: ft_unaccounted={prisma['ft_unaccounted']}, uncertain={prisma['uncertain_record_ids']}")

    # Compare against any manually reported counts
    reported_prisma = spec.get("prisma_reported") or {}
    if isinstance(reported_prisma, dict) and reported_prisma:
        mismatches = []
        for k in ("records_identified", "duplicate_records_removed", "records_screened", "records_excluded_ta", "reports_sought_retrieval", "reports_not_retrieved", "reports_assessed_eligibility", "reports_excluded_ft", "studies_included"):
            if k in reported_prisma and reported_prisma[k] != prisma[k]:
                mismatches.append(f"{k}: reported={reported_prisma[k]} != recomputed={prisma[k]}")
        checks["prisma_reported_match"] = "PASS" if not mismatches else "WARN"
        for mm in mismatches:
            warnings.append(f"PRISMA reported count mismatch -> {mm}")

    # 2. Record coverage vs indexed corpus
    indexed_ids = {str(r.get("record_id")) for r in corpus}
    screened_ids = {str(r.get("record_id")) for r in (screening.get("records") or [])}
    missing_recs = sorted(indexed_ids - screened_ids)
    extra_recs = sorted(screened_ids - indexed_ids) if indexed_ids else []
    checks["corpus_coverage"] = "PASS" if not missing_recs else "WARN"
    if missing_recs:
        warnings.append(f"{len(missing_recs)} indexed record(s) missing from screening.records: {missing_recs[:8]}")
    if extra_recs:
        warnings.append(f"{len(extra_recs)} screening record(s) not present in auto-indexed local corpus (verify real source!): {extra_recs[:8]}")

    # 3. Criteria definition & exclusion clause traceability + anti-contradiction
    crit = spec.get("eligibility_criteria") or {}
    ic_ids = {str(c.get("id")) for c in (crit.get("inclusion") or []) if c.get("id")}
    ec_ids = {str(c.get("id")) for c in (crit.get("exclusion") or []) if c.get("id")}
    all_cids = ic_ids | ec_ids
    clause_issues = 0
    for r in (screening.get("records") or []):
        rid = str(r.get("record_id") or "")
        ta = str(r.get("ta_decision") or "").lower()
        ft = str(r.get("ft_decision") or "").lower()
        if ta and ta not in VALID_TA_DECISIONS:
            warnings.append(f"Record {rid}: invalid ta_decision {ta!r}")
            clause_issues += 1
        if ft and ft not in VALID_FT_DECISIONS:
            warnings.append(f"Record {rid}: invalid ft_decision {ft!r}")
            clause_issues += 1
        if ta == "exclude":
            cids = [str(x) for x in (r.get("ta_clause_ids") or [])]
            if not cids and not str(r.get("ta_reason") or "").strip():
                warnings.append(f"Record {rid}: excluded at T/A without clause_id or reason")
                clause_issues += 1
            for cid in cids:
                if all_cids and cid not in all_cids:
                    warnings.append(f"Record {rid}: unknown T/A clause_id {cid!r}")
                    clause_issues += 1
        if ft == "exclude":
            cids = [str(x) for x in (r.get("ft_clause_ids") or [])]
            if not cids and not str(r.get("ft_reason") or "").strip():
                warnings.append(f"Record {rid}: excluded at FT without clause_id or reason")
                clause_issues += 1
            for cid in cids:
                if all_cids and cid not in all_cids:
                    warnings.append(f"Record {rid}: unknown FT clause_id {cid!r}")
                    clause_issues += 1
        if ta == "include" and ft == "include":
            ec_hit = [x for x in (r.get("ta_clause_ids") or []) + (r.get("ft_clause_ids") or []) if str(x) in ec_ids]
            if ec_hit:
                warnings.append(f"Record {rid}: included despite citing exclusion clause(s) {ec_hit}")
                clause_issues += 1
    checks["criteria_traceability"] = "PASS" if clause_issues == 0 else "WARN"

    # 4. Unresolved dual-pass screening discrepancies
    unresolved_disc = [d for d in prisma["discrepancies"] if not d["resolved"]]
    checks["dual_pass_arbitration"] = "PASS" if not unresolved_disc else "WARN"
    if unresolved_disc:
        warnings.append(f"{len(unresolved_disc)} unresolved dual-pass screening disagreement(s)")

    # 5. Boolean search syntax & local dry-run recall
    queries = (spec.get("search_strategy") or {}).get("queries") or []
    inc_set = set(prisma["included_record_ids"])
    query_evals: list[dict[str, Any]] = []
    syntax_errs = 0
    for qi, qobj in enumerate(queries, start=1):
        qstr = qobj if isinstance(qobj, str) else str(qobj.get("query") or "")
        db = f"Q{qi}" if isinstance(qobj, str) else str(qobj.get("database") or f"Q{qi}")
        ev = evaluate_boolean_query(qstr, corpus)
        missed_inc = sorted(inc_set - set(ev["local_hit_ids"])) if (ev["valid_syntax"] and corpus and inc_set) else []
        recall = (len(inc_set) - len(missed_inc)) / len(inc_set) if (ev["valid_syntax"] and corpus and inc_set) else None
        if not ev["valid_syntax"]:
            syntax_errs += 1
            warnings.append(f"Search query [{db}] syntax error: {ev['error']}")
        elif recall is not None and recall < 1.0:
            warnings.append(f"Search query [{db}] local dry-run missed {len(missed_inc)} included record(s): {missed_inc[:5]}")
        query_evals.append({
            "database": db,
            "query": qstr,
            "intent": "" if isinstance(qobj, str) else str(qobj.get("intent") or ""),
            "valid_syntax": ev["valid_syntax"],
            "error": ev["error"],
            "local_hit_count": ev["local_hit_count"],
            "local_hit_ids": ev["local_hit_ids"],
            "included_recall": round(recall, 4) if recall is not None else None,
            "missed_included_ids": missed_inc,
        })
    checks["boolean_query_syntax"] = "PASS" if (syntax_errs == 0 and (len(queries) > 0 or not corpus)) else "WARN"
    if not queries:
        warnings.append("No executable boolean search queries listed in search_strategy.queries")

    # 6. Quality / RoB appraisal completeness & anti-vague guard
    qa = spec.get("quality_appraisal") or {}
    qa_studies = qa.get("studies") or []
    qa_ids = {str(s.get("record_id") or s.get("study_id") or "") for s in qa_studies}
    missing_qa = sorted(inc_set - qa_ids)
    tier_counts: Counter[str] = Counter()
    qa_rows: list[dict[str, Any]] = []
    qa_issues = 0
    for st in qa_studies:
        sid = str(st.get("record_id") or st.get("study_id") or "")
        overall = str(st.get("overall_rating") or st.get("overall") or "unclear").strip()
        tier_counts[overall.lower()] += 1
        dims = st.get("domains") or st.get("ratings") or []
        if not dims:
            warnings.append(f"Quality appraisal for {sid} has zero domain judgments (vague one-liner prohibited)")
            qa_issues += 1
        if VAGUE_QUALITY_ONLY.match(str(st.get("rationale") or overall)):
            if not dims:
                qa_issues += 1
        if not str(st.get("impact_on_synthesis") or "").strip():
            warnings.append(f"Quality appraisal for {sid} missing impact_on_synthesis sensitivity note")
        for dm in (dims if isinstance(dims, list) else [{"domain": k, **(v if isinstance(v, dict) else {"rating": v})} for k, v in dims.items()]):
            d_name = str(dm.get("domain") or "")
            d_rate = str(dm.get("rating") or "unclear").lower()
            d_quote = str(dm.get("evidence") or dm.get("quote") or "")
            d_loc = str(dm.get("location") or "")
            aln = _align_quote_against_index(d_quote, sid, d_loc, paras_by_source, para_by_id, all_paras) if d_quote else {"matched": False, "level": None, "suggested_paragraph_id": None}
            if d_rate not in VALID_ROB_LEVELS:
                warnings.append(f"Quality appraisal {sid}.{d_name}: non-standard rating {d_rate!r}")
            qa_rows.append({
                "record_id": sid, "domain": d_name, "rating": d_rate,
                "rationale": dm.get("rationale", ""), "location": d_loc,
                "evidence_quote": d_quote, "quote_verified": aln["matched"],
                "match_level": aln["level"] or "", "overall_rating": overall,
                "impact_on_synthesis": st.get("impact_on_synthesis", ""),
            })
    if missing_qa:
        warnings.append(f"Included study(ies) missing quality appraisal: {missing_qa[:8]}")
    checks["quality_appraisal_coverage"] = "PASS" if (not missing_qa and qa_issues == 0) else "WARN"
    rob_summary = {"tier_counts": dict(tier_counts), "appraised_included": len(inc_set & qa_ids), "missing_included": missing_qa}

    # 7. Evidence matrix & claims 5-level quote alignment + unit drift guard
    ev_rows: list[dict[str, Any]] = []
    ev_matched = 0
    for em in (spec.get("evidence_matrix") or []):
        sid = str(em.get("source_id") or em.get("record_id") or "")
        loc = str(em.get("location") or "")
        qt = str(em.get("evidence_quote") or em.get("quote") or "")
        aln = _align_quote_against_index(qt, sid, loc, paras_by_source, para_by_id, all_paras)
        if aln["matched"]:
            ev_matched += 1
        elif qt and all_paras:
            warnings.append(f"Evidence matrix {sid}: quote did not snap against local index: {qt[:60]!r}")
        if aln.get("suggested_paragraph_id"):
            warnings.append(f"Evidence matrix {sid}: location {loc!r} mismatched; suggested={aln['suggested_paragraph_id']}")
        for di in _check_unit_and_subject_drift(str(em.get("key_findings") or ""), qt):
            warnings.append(f"Unit drift in evidence_matrix[{sid}]: {di}")
        ev_rows.append({
            "record_id": em.get("record_id", sid),
            "source_id": sid,
            "study_design": em.get("study_design", ""),
            "population_or_object": em.get("population_or_object", ""),
            "intervention_or_method": em.get("intervention_or_method", ""),
            "comparator": em.get("comparator", ""),
            "sample_size": em.get("sample_size", ""),
            "key_findings": em.get("key_findings", ""),
            "effect_or_metrics": em.get("effect_or_metrics", ""),
            "limitations": em.get("limitations", ""),
            "location": loc,
            "evidence_quote": qt,
            "quote_verified": aln["matched"],
            "match_level": aln["level"] or "",
            "suggested_paragraph_id": aln.get("suggested_paragraph_id") or "",
        })

    claims_out: list[dict[str, Any]] = []
    claims_matched = 0
    for ci, cl in enumerate(spec.get("claims") or [], start=1):
        cid = str(cl.get("claim_id") or f"CL-{ci:02d}")
        sid = str(cl.get("source_id") or "")
        loc = str(cl.get("location") or "")
        qt = str(cl.get("evidence") or cl.get("quote") or "")
        text = str(cl.get("statement") or cl.get("claim") or "")
        aln = _align_quote_against_index(qt, sid, loc, paras_by_source, para_by_id, all_paras)
        if aln["matched"]:
            claims_matched += 1
        elif qt and all_paras:
            warnings.append(f"Claim {cid} ({sid}): quote ungrounded in local index: {qt[:60]!r}")
        elif not qt and str(cl.get("kind") or "") not in ("gap", "undeterminable", "boundary"):
            warnings.append(f"Claim {cid}: missing evidence quote")
        if aln.get("suggested_paragraph_id"):
            warnings.append(f"Claim {cid}: location {loc!r} mismatched; suggested={aln['suggested_paragraph_id']}")
        for di in _check_unit_and_subject_drift(text, qt):
            warnings.append(f"Unit drift in claim {cid}: {di}")
        claims_out.append({**cl, "claim_id": cid, "quote_verified": aln["matched"], "match_level": aln["level"], "suggested_paragraph_id": aln.get("suggested_paragraph_id")})
    checks["quote_grounding"] = "PASS" if (not all_paras or (ev_matched == len(ev_rows) and claims_matched == len(claims_out))) else "WARN"

    # 8. Overclaim / bounded-scope guard
    overclaims: list[str] = []
    scan_blob = answer_md + "\n" + "\n".join(str(c.get("statement") or c.get("claim") or "") for c in claims_out)
    for label, pat in GLOBAL_OVERCLAIM_RE:
        m = pat.search(scan_blob)
        if m:
            overclaims.append(f"{label}: {m.group(0)!r}")
            warnings.append(f"Bounded-scope overclaim detected ({label}): {m.group(0)!r}")
    checks["bounded_scope_guard"] = "PASS" if not overclaims else "WARN"

    # 9. Conflict matrix export
    cf_rows = []
    for i, cf in enumerate(spec.get("conflict_matrix") or [], start=1):
        cf_rows.append({
            "conflict_id": cf.get("conflict_id", f"CF-{i:02d}"),
            "topic": cf.get("topic", ""),
            "position_a": cf.get("position_a", ""),
            "sources_a": cf.get("sources_a", ""),
            "locator_a": cf.get("locator_a", ""),
            "position_b": cf.get("position_b", ""),
            "sources_b": cf.get("sources_b", ""),
            "locator_b": cf.get("locator_b", ""),
            "explanation": cf.get("explanation", ""),
            "resolution_status": cf.get("resolution_status", "unresolved_heterogeneity"),
        })

    # Write CSV / JSON / Markdown outputs
    scr_rows = []
    for r in (screening.get("records") or []):
        ta = str(r.get("ta_decision") or "").lower()
        ft = str(r.get("ft_decision") or "").lower()
        final_st = "duplicate" if ta == "duplicate" else (
            "removed_other" if ta == "removed_other" else (
                "excluded_ta" if ta == "exclude" else (
                    "not_retrieved" if ft == "not_retrieved" else (
                        "excluded_ft" if ft == "exclude" else (
                            "included" if (ft == "include" or (ta == "include" and ft in ("", "not_applicable"))) else "uncertain"
                        )
                    )
                )
            )
        )
        r1t, r2t = str(r.get("ta_r1_decision") or ""), str(r.get("ta_r2_decision") or "")
        scr_rows.append({
            "record_id": r.get("record_id", ""), "source_id": r.get("source_id", ""),
            "title": r.get("title", ""), "year": r.get("year", ""), "doi": r.get("doi", ""),
            "database": r.get("database", ""),
            "is_duplicate": ta == "duplicate", "duplicate_of": r.get("duplicate_of") or "",
            "ta_r1": r1t, "ta_r2": r2t, "ta_conflict": bool(r1t and r2t and r1t != r2t),
            "ta_decision": ta, "ta_clause_ids": ";".join(str(x) for x in (r.get("ta_clause_ids") or [])),
            "ta_reason_code": r.get("ta_reason_code", ""), "ta_reason": r.get("ta_reason", ""),
            "ft_available": r.get("ft_available", ""),
            "ft_r1": r.get("ft_r1_decision", ""), "ft_r2": r.get("ft_r2_decision", ""),
            "ft_decision": ft, "ft_clause_ids": ";".join(str(x) for x in (r.get("ft_clause_ids") or [])),
            "ft_reason_code": r.get("ft_reason_code", ""), "ft_reason": r.get("ft_reason", ""),
            "arbitration_note": r.get("arbitration_note", ""),
            "final_status": final_st, "evidence_locator": r.get("evidence_locator", ""),
        })

    _write_csv_lf(output_dir / "screening-log.csv", [
        "record_id", "source_id", "title", "year", "doi", "database", "is_duplicate", "duplicate_of",
        "ta_r1", "ta_r2", "ta_conflict", "ta_decision", "ta_clause_ids", "ta_reason_code", "ta_reason",
        "ft_available", "ft_r1", "ft_r2", "ft_decision", "ft_clause_ids", "ft_reason_code", "ft_reason",
        "arbitration_note", "final_status", "evidence_locator",
    ], scr_rows)
    _write_csv_lf(output_dir / "evidence-matrix.csv", [
        "record_id", "source_id", "study_design", "population_or_object", "intervention_or_method",
        "comparator", "sample_size", "key_findings", "effect_or_metrics", "limitations",
        "location", "evidence_quote", "quote_verified", "match_level", "suggested_paragraph_id",
    ], ev_rows)
    _write_csv_lf(output_dir / "quality-appraisal.csv", [
        "record_id", "domain", "rating", "rationale", "location", "evidence_quote",
        "quote_verified", "match_level", "overall_rating", "impact_on_synthesis",
    ], qa_rows)
    _write_csv_lf(output_dir / "conflict-matrix.csv", [
        "conflict_id", "topic", "position_a", "sources_a", "locator_a",
        "position_b", "sources_b", "locator_b", "explanation", "resolution_status",
    ], cf_rows)
    write_json_lf(output_dir / "prisma-flow.json", prisma)

    artifacts = [
        "result.json", "systematic-review-report.md", "prisma-flow.json",
        "screening-log.csv", "evidence-matrix.csv", "quality-appraisal.csv",
        "conflict-matrix.csv", "validation.json",
    ]
    sources_list = [{"source_id": e["file"], "sha256": e["sha256"], "bytes": e["bytes"]} for e in (m_index.get("inventory") or [])]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    desired_status = str(spec.get("status") or "answered")
    mapped_status = map_status_to_enum(desired_status, status_enum)

    raw_result = {
        "case_id": case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")),
        "status": mapped_status,
        "summary": answer_md.strip()[:2000] if answer_md.strip() else f"Systematic review completed: {prisma['records_identified']} identified, {prisma['studies_included']} included.",
        "research_question": spec.get("research_question", {}),
        "search_strategy": {**(spec.get("search_strategy") or {}), "query_evaluations": query_evals},
        "eligibility_criteria": crit,
        "prisma_flow": prisma,
        "screening_log": scr_rows,
        "quality_appraisal": {**(qa or {}), "summary": rob_summary},
        "evidence_matrix": ev_rows,
        "claims": claims_out,
        "conflict_matrix": cf_rows,
        "research_gaps": spec.get("research_gaps") or [],
        "deliverable": {
            "report_file": "systematic-review-report.md",
            "prisma_file": "prisma-flow.json",
            "screening_log_csv": "screening-log.csv",
            "evidence_matrix_csv": "evidence-matrix.csv",
            "quality_appraisal_csv": "quality-appraisal.csv",
            "conflict_matrix_csv": "conflict-matrix.csv",
            "answer_markdown": answer_md.strip(),
        },
        "result": {
            "protocol_version": spec.get("protocol_version", "1.0.0"),
            "review_mode": spec.get("review_mode", "standard"),
            "prisma_flow": prisma,
            "query_evaluations": query_evals,
            "quality_summary": rob_summary,
            "answer_markdown": answer_md.strip(),
            "artifacts": artifacts,
            "change_log": spec.get("change_log") or [],
        },
        "sources": sources_list,
        "uncertainties": spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
        "uncertainty": spec.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
        "change_log": spec.get("change_log") or [],
    }
    adapted = adapt_result_to_contract(raw_result, case_obj)
    result_path = output_dir / "result.json"
    clear_checkpoint_marker(work_dir)
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    validation = {
        "engine_version": ENGINE_VERSION,
        "case_id": adapted.get("case_id"),
        "status": adapted.get("status"),
        "valid": len(errors) == 0,
        "checks": checks,
        "metrics": {
            "records_identified": prisma["records_identified"],
            "duplicates_removed": prisma["duplicate_records_removed"],
            "records_screened": prisma["records_screened"],
            "reports_not_retrieved": prisma["reports_not_retrieved"],
            "studies_included": prisma["studies_included"],
            "queries_checked": len(query_evals),
            "queries_valid_syntax": sum(1 for q in query_evals if q["valid_syntax"]),
            "evidence_quotes_verified": f"{ev_matched}/{len(ev_rows)}",
            "claim_quotes_verified": f"{claims_matched}/{len(claims_out)}",
            "conflicts_recorded": len(cf_rows),
            "overclaims_flagged": len(overclaims),
            "agreement_ta": prisma["agreement_ta"],
            "agreement_ft": prisma["agreement_ft"],
        },
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", validation)
    report_md = _render_report_md(spec, prisma, query_evals, rob_summary, validation, answer_md)
    write_text_lf(output_dir / "systematic-review-report.md", report_md)

    print(f"=== systematic-literature-review build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={validation['valid']}")
    print(
        f"PRISMA: id={prisma['records_identified']} dup={prisma['duplicate_records_removed']} "
        f"scr={prisma['records_screened']} ex_ta={prisma['records_excluded_ta']} "
        f"nret={prisma['reports_not_retrieved']} ft={prisma['reports_assessed_eligibility']} "
        f"ex_ft={prisma['reports_excluded_ft']} inc={prisma['studies_included']} "
        f"conserved={prisma['conservation_ok']}"
    )
    print(
        f"queries={validation['metrics']['queries_valid_syntax']}/{len(query_evals)} | "
        f"ev_quotes={ev_matched}/{len(ev_rows)} | claim_quotes={claims_matched}/{len(claims_out)} | "
        f"conflicts={len(cf_rows)} | kappa_ta={prisma['agreement_ta']['kappa']}"
    )
    print(f"errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    if len(warnings) > 10:
        print(f"  ... {len(warnings) - 10} more warnings in validation.json")
    print(f"wrote: {output_dir} ({len(artifacts)} files)")
    return 1 if (args.strict and (errors or warnings)) else (1 if errors and args.strict else 0)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="review_engine.py",
        description="Deterministic systematic literature review engine (PRISMA 2020, boolean query dry-run, dual-pass kappa, RoB, 5-level quote alignment).",
    )
    sub = p.add_subparsers(dest="command", required=True)

    pi = sub.add_parser("init", help="Index input materials, detect duplicates, emit starter spec and early partial checkpoint.")
    pi.add_argument("--case", default="/input/case.json", help="Path to case.json")
    pi.add_argument("--input", default="/input", help="Input directory to scan")
    pi.add_argument("--work", default="/app/work", help="Working directory for intermediate files")
    pi.add_argument("--output", default="/app/output", help="Output directory for early checkpoint")
    pi.add_argument("--material", action="append", default=[], help="Optional extra material file path (repeatable)")
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Validate spec, recompute PRISMA flow, check boolean queries & quotes, write /app/output.")
    pb.add_argument("--spec", required=True, help="Path to review-spec.json")
    pb.add_argument("--answer-file", default="", help="Optional Markdown synthesis narrative file")
    pb.add_argument("--case", default="/input/case.json", help="Path to case.json")
    pb.add_argument("--index", default="/app/work/material-index.json", help="Path to material-index.json")
    pb.add_argument("--work", default="/app/work", help="Working directory")
    pb.add_argument("--output", default="/app/output", help="Output directory")
    pb.add_argument("--strict", action="store_true", help="Exit with code 1 if any error or warning is raised")
    pb.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
