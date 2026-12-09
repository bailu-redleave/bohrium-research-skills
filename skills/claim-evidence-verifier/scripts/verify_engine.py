#!/usr/bin/env python3
"""Claim Evidence Verifier Engine (v1.0.0).

Deterministic Python 3.9+ stdlib engine (optional silent PyMuPDF/python-docx) for
auditing scientific claims against literature corpora:
  1. `init`: Parses `/input/claims-to-verify.json` (and fallbacks), indexes all
     source papers/tables into section+paragraph+page units, pre-ranks candidate
     evidence paragraphs per claim, flags compound/negation/numeric/comparator
     cues, and writes an honest non-overwriting early partial checkpoint.
  2. `build`: Enforces 10 deterministic verification audits (100% claim coverage,
     4-level verdict taxonomy, compound sub-claim aggregation consistency, 5-level
     lossless quote grounding, unsupported-extrapolation vs contradiction guard,
     negation/significance/comparator polarity guard, unit/numeric drift guard,
     dual-source conflict guard, secondary-citation guard, strict harness contract)
     and renders scannable Evidence Cards, CSVs, conflict/limits log, and result.json.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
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

ENGINE_VERSION = "2.0.0"

ALLOWED_VERDICTS = (
    "supported",
    "partially_supported",
    "contradicted",
    "insufficient_evidence",
)
ALLOWED_DIMENSIONS = ("fact", "comparison", "causal", "scope")
VERDICT_ALIASES = {
    "supported": "supported",
    "support": "supported",
    "fully_supported": "supported",
    "entailed": "supported",
    "partially_supported": "partially_supported",
    "partial": "partially_supported",
    "partial_support": "partially_supported",
    "qualified": "partially_supported",
    "mixed": "partially_supported",
    "contradicted": "contradicted",
    "refuted": "contradicted",
    "disproved": "contradicted",
    "unsupported_contradicted": "contradicted",
    "insufficient_evidence": "insufficient_evidence",
    "insufficient": "insufficient_evidence",
    "not_enough_information": "insufficient_evidence",
    "nei": "insufficient_evidence",
    "unverifiable": "insufficient_evidence",
    "not_reported": "insufficient_evidence",
    "undetermined": "insufficient_evidence",
}

SKIP_META_FILENAMES = {
    "case.json",
    "task.md",
    "claims-to-verify.json",
    "claims_to_verify.json",
    "claims.json",
}
TEXT_EXTS = {".md", ".txt", ".rst", ".tex", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".html", ".htm"}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "is",
    "have", "has", "had", "been", "being", "their", "there", "these", "those", "such",
    "into", "than", "then", "also", "only", "both", "each", "more", "most", "some",
    "other", "after", "before", "between", "during", "under", "over", "about", "above",
    "below", "using", "used", "study", "studies", "paper", "results", "result", "show",
    "shows", "showed", "shown", "found", "reported", "report", "data", "analysis",
}

COMPOUND_RE = re.compile(
    r"(;\s*\S|\b(?:and also|as well as|whereas|while|although|however|moreover|furthermore|in addition|both\b.+\band|not only\b.+\bbut also)\b|并且|同时|而且|然而|但是|以及|既.+又|不仅.+而且)",
    re.I,
)
NEGATION_RE = re.compile(
    r"(\b(?:no|not|never|neither|nor|without|none|lack(?:s|ed|ing)?|fail(?:s|ed|ing)?\s+to|non-?significant|insignificant|n\.?s\.?|null\s+effect|no\s+significant|did\s+not|does\s+not|cannot|unable\s+to)\b|无显著|未显著|不显著|未见|并非|没有|未能|未观察到|未发现|无差异)",
    re.I,
)
SIGNIFICANCE_RE = re.compile(
    r"(\bp\s*[<>=≤≥]\s*0?\.\d+|\b(?:statistically\s+significant|non-?significant|insignificant|n\.?s\.?|fdr|q\s*[<>=]\s*0?\.\d+|95%\s*ci|confidence\s+interval|p-?value|anova|t-?test)\b|显著性|统计学意义|置信区间)",
    re.I,
)
CAUSAL_RE = re.compile(
    r"(\b(?:cause[sd]?|driv(?:e[sn]?|ing)|induc(?:e[sd]?|ing)|lead(?:s|ing)?\s+to|result(?:s|ed|ing)?\s+in|mediat(?:e[sd]?|ing)|trigger(?:s|ed|ing)?|prevent(?:s|ed|ing)?|due\s+to|because\s+of|directly\s+regulat(?:e[sd]?|ing))\b|导致|引起|驱动|诱导|介导|引发|造成|直接调控)",
    re.I,
)
SCOPE_RE = re.compile(
    r"(\b(?:all|every|always|never|only|exclusively|universal(?:ly)?|generaliz(?:e[sd]?|able)|in\s+vivo|in\s+vitro|clinical|human(?:s)?|patient(?:s)?|mice|mouse|murine|rat(?:s)?|cell\s+line|across\s+all|broadly)\b|所有|全部|普遍|总是|仅|临床|人体|体内|体外|小鼠|跨物种)",
    re.I,
)
UP_COMP_RE = re.compile(
    r"(\b(?:higher|greater|more\s+than|increas(?:e[sd]?|ing)|elevat(?:e[sd]?|ing)|improv(?:e[sd]?|ing)|outperform(?:s|ed|ing)?|exceed(?:s|ed|ing)?|superior|enhanc(?:e[sd]?|ing)|upregulat(?:e[sd]?|ing)|faster|larger|stronger)\b|高于|大于|超过|增加|提高|提升|优于|上调|增强)",
    re.I,
)
DOWN_COMP_RE = re.compile(
    r"(\b(?:lower|less\s+than|fewer|decreas(?:e[sd]?|ing)|reduc(?:e[sd]?|ing)|declin(?:e[sd]?|ing)|inferior|worse|downregulat(?:e[sd]?|ing)|suppress(?:e[sd]?|ing)|inhibit(?:s|ed|ing)|slower|smaller|weaker)\b|低于|小于|减少|降低|下降|劣于|下调|抑制|减弱)",
    re.I,
)
NULL_EFFECT_QUOTE_RE = re.compile(
    r"(\b(?:no\s+significant\s+(?:difference|effect|change|improvement|association|correlation)|not\s+statistically\s+significant|non-?significant|p\s*[>≥]\s*0\.05|did\s+not\s+(?:significantly\s+)?(?:increase|decrease|improve|differ|affect|change|exceed|outperform)|failed\s+to\s+(?:reach\s+significance|improve|show|demonstrate|confirm))\b|无显著差异|没有显著|未达显著|未见显著|无统计学意义)",
    re.I,
)
EXTRAPOLATION_RATIONALE_RE = re.compile(
    r"(\b(?:not\s+mentioned|not\s+reported|not\s+tested|not\s+evaluated|not\s+studied|not\s+addressed|no\s+evidence|does\s+not\s+(?:mention|report|test|state|provide|address)|extrapolat(?:ion|ed|es|ing)|beyond\s+the\s+scope|cannot\s+be\s+determined|insufficient\s+evidence|untested\s+(?:population|species|condition|setting))\b|未提及|未报告|未测试|未验证|缺乏证据|原文未说明|超出范围|过度外推|无法由原文确定)",
    re.I,
)
EXPLICIT_REFUTE_RE = re.compile(
    r"(\b(?:contradict(?:s|ed|ing)|refut(?:e[sd]?|ing)|disprov(?:e[sd]?|ing)|opposite|instead\s+of|rather\s+than|actually\s+(?:lower|higher|decreased|increased|less|more)|in\s+fact|contrary\s+to|explicitly\s+(?:states|reports|shows|found)\s+(?:no|that|the\s+opposite)|reversed|directly\s+conflicts)\b|相反|矛盾|反驳|实际为|实为|并非如此|与原文.+相悖|方向相反)",
    re.I,
)
SECONDARY_CITE_RE = re.compile(
    r"(\b[A-Z][a-z]+(?:\s+et\s+al\.?)?,?\s*\(?(?:19|20)\d{2}[a-z]?\)?|\[\d+(?:[,\s–-]+\d+)*\]|\b(?:cited\s+in|according\s+to|previously\s+reported\s+by|as\s+shown\s+by)\b|转引|据.+报道)",
    re.I,
)
P_VAL_NUM_RE = re.compile(r"\bp\s*[<>=≤≥]\s*(0?\.\d+)\b", re.I)
UNIT_PAIR_RE = re.compile(
    r"(-?\d+(?:,\d{3})*(?:\.\d+)?)\s*(kg|g|mg|ug|µg|μg|ng|pg|L|mL|uL|µL|μL|M|mM|uM|µM|μM|nM|pM|km|m|cm|mm|um|µm|μm|nm|pm|ms|s|min|h|hr|hrs|days?|weeks?|months?|years?|%|fold|x|°C|K|kDa|Da|bp|kb|Mb|Hz|kHz|MHz|GHz)\b"
)
UNIT_FAMILY = {
    "kg": ("mass", 1e3), "g": ("mass", 1.0), "mg": ("mass", 1e-3),
    "ug": ("mass", 1e-6), "µg": ("mass", 1e-6), "μg": ("mass", 1e-6),
    "ng": ("mass", 1e-9), "pg": ("mass", 1e-12),
    "L": ("vol", 1.0), "mL": ("vol", 1e-3), "uL": ("vol", 1e-6), "µL": ("vol", 1e-6), "μL": ("vol", 1e-6),
    "M": ("conc", 1.0), "mM": ("conc", 1e-3), "uM": ("conc", 1e-6), "µM": ("conc", 1e-6), "μM": ("conc", 1e-6),
    "nM": ("conc", 1e-9), "pM": ("conc", 1e-12),
    "km": ("len", 1e3), "m": ("len", 1.0), "cm": ("len", 1e-2), "mm": ("len", 1e-3),
    "um": ("len", 1e-6), "µm": ("len", 1e-6), "μm": ("len", 1e-6), "nm": ("len", 1e-9), "pm": ("len", 1e-12),
    "ms": ("time", 1e-3), "s": ("time", 1.0), "min": ("time", 60.0), "h": ("time", 3600.0),
    "hr": ("time", 3600.0), "hrs": ("time", 3600.0),
    "%": ("pct", 1.0), "fold": ("fold", 1.0), "x": ("fold", 1.0),
}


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
    en = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text)]
    zh = re.findall(r"[\u4e00-\u9fff]{2,4}", text)
    nums = extract_numeric_tokens(text)
    out = [t for t in en if t not in STOPWORDS]
    out.extend(zh)
    out.extend(nums)
    return out


def _detect_section_heading(block: str) -> str | None:
    first = block.splitlines()[0].strip()
    m = re.match(r"^#{1,6}\s+(.+)$", first)
    if m:
        return m.group(1).strip()[:90]
    m2 = re.match(
        r"^(?:(\d+(?:\.\d+)*)\s+)?(abstract|introduction|background|methods?|materials?\s+and\s+methods?|results?|discussion|conclusions?|limitations?|references?|supplementary|appendix|table\s+\d+[^:\n]*|figure\s+\d+[^:\n]*|摘要|引言|方法|结果|讨论|局限|结论|参考文献)\b[:.\s-]*(.*)$",
        first,
        re.I,
    )
    if m2 and len(first) <= 100:
        return first[:90]
    return None


def _split_text_blocks(text: str, source_id: str, page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    buf: list[str] = []
    start_line = 1

    def flush(end_line: int) -> None:
        nonlocal cur_sec
        blk = "\n".join(buf).strip()
        if not blk:
            return
        sec_hit = _detect_section_heading(blk)
        if sec_hit:
            cur_sec = sec_hit
        # Split overly long blocks (> 1800 chars) on sentence boundaries for crisp retrieval
        chunks = [blk]
        if len(blk) > 1800:
            chunks = []
            cur_c = ""
            for sent in re.split(r"(?<=[.!?。！？])\s+", blk):
                if cur_c and len(cur_c) + len(sent) > 1400:
                    chunks.append(cur_c.strip())
                    cur_c = sent
                else:
                    cur_c = f"{cur_c} {sent}".strip() if cur_c else sent
            if cur_c.strip():
                chunks.append(cur_c.strip())
        for sub in chunks:
            idx = len(paras) + 1
            pid = f"{source_id}:p{page}:P{idx:03d}" if page is not None else f"{source_id}:P{idx:03d}"
            paras.append({
                "paragraph_id": pid,
                "source_id": source_id,
                "section": cur_sec,
                "page": page,
                "line_start": start_line,
                "line_end": end_line,
                "text": sub[:4000],
            })

    for ln_no, ln in enumerate(raw_lines, start=1):
        if not ln.strip():
            if buf:
                flush(ln_no - 1)
                buf = []
        else:
            if not buf:
                start_line = ln_no
            buf.append(ln)
    if buf:
        flush(len(raw_lines))
    return paras


def _extract_source_paragraphs(path: pathlib.Path, rel_id: str, alerts: list[str]) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        fitz_mod = try_import_pymupdf()
        if fitz_mod is None:
            alerts.append(f"PDF {rel_id}: PyMuPDF not installed; cannot extract text layer directly.")
            return []
        paras: list[dict[str, Any]] = []
        empty_pages = 0
        total_pages = 0
        try:
            doc = fitz_mod.open(str(path))
            try:
                total_pages = len(doc)
                for pno in range(total_pages):
                    txt = doc[pno].get_text("text") or ""
                    if len(txt.strip()) < 25:
                        empty_pages += 1
                    else:
                        paras.extend(_split_text_blocks(txt, rel_id, page=pno + 1))
            finally:
                doc.close()
        except Exception as exc:
            alerts.append(f"PDF {rel_id}: parse error ({exc}).")
            return []
        if total_pages > 0 and empty_pages == total_pages:
            alerts.append(f"PDF {rel_id}: 0/{total_pages} pages have extractable text layer (possible scanned PDF; OCR required or report runtime limit).")
        elif total_pages > 0 and empty_pages > 0:
            alerts.append(f"PDF {rel_id}: {empty_pages}/{total_pages} pages appear sparse/image-only.")
        return paras

    if ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is None:
            alerts.append(f"DOCX {rel_id}: python-docx unavailable.")
            return []
        try:
            d = docx_mod.Document(str(path))
            lines = [p.text.strip() for p in d.paragraphs if p.text.strip()]
            for ti, tbl in enumerate(d.tables, start=1):
                for ri, row in enumerate(tbl.rows, start=1):
                    vals = [c.text.strip().replace("\n", " ") for c in row.cells]
                    if any(vals):
                        lines.append(f"Table {ti} Row {ri}: " + " | ".join(vals))
            return _split_text_blocks("\n\n".join(lines), rel_id)
        except Exception as exc:
            alerts.append(f"DOCX {rel_id}: parse error ({exc}).")
            return []

    if ext in (".xml", ".html", ".htm"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            root = ET.fromstring(raw)
            blocks: list[str] = []
            for elem in root.iter():
                tag = elem.tag.split("}")[-1].lower()
                if tag in ("title", "article-title", "abstract", "p", "caption", "label", "tr"):
                    txt = " ".join(t.strip() for t in elem.itertext() if t.strip())
                    if txt and len(txt) >= 10:
                        prefix = f"## {txt}" if tag in ("title", "article-title") else txt
                        blocks.append(prefix)
            if blocks:
                return _split_text_blocks("\n\n".join(blocks), rel_id)
        except Exception:
            pass
        plain = re.sub(r"<[^>]+>", " ", raw)
        return _split_text_blocks(plain, rel_id)

    if ext in (".csv", ".tsv"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
        if not rows:
            return []
        header = rows[0]
        paras = []
        for ri, row in enumerate(rows[1:], start=1):
            pairs = [f"{header[ci] if ci < len(header) else f'col{ci+1}'}={val}" for ci, val in enumerate(row)]
            txt = f"Row {ri}: " + "; ".join(pairs)
            paras.append({
                "paragraph_id": f"{rel_id}:R{ri:03d}",
                "source_id": rel_id,
                "section": f"Table ({path.name})",
                "page": None,
                "line_start": ri + 1,
                "line_end": ri + 1,
                "text": txt[:4000],
            })
        return paras

    if ext == ".json":
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                lines = []
                for k, v in obj.items():
                    if isinstance(v, (str, int, float, bool)):
                        lines.append(f"## {k}\n{v}")
                    else:
                        lines.append(f"## {k}\n{json.dumps(v, ensure_ascii=False)}")
                return _split_text_blocks("\n\n".join(lines), rel_id)
            if isinstance(obj, list):
                lines = [f"Item {i}: {json.dumps(it, ensure_ascii=False)}" for i, it in enumerate(obj, start=1)]
                return _split_text_blocks("\n\n".join(lines), rel_id)
        except Exception:
            pass
        return _split_text_blocks(raw, rel_id)

    if ext in TEXT_EXTS:
        raw = path.read_text(encoding="utf-8", errors="replace")
        return _split_text_blocks(raw, rel_id)

    return []


def _extract_claims_from_obj(obj: Any, origin: str) -> list[dict[str, Any]]:
    raw_items: list[Any] = []
    if isinstance(obj, list):
        raw_items = obj
    elif isinstance(obj, dict):
        for key in ("claims", "claims_to_verify", "audit_claims", "items", "questions", "statements", "entries"):
            val = obj.get(key)
            if isinstance(val, list) and val:
                raw_items = val
                break
        if not raw_items and isinstance(obj.get("claim"), str):
            raw_items = [obj]

    claims: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items, start=1):
        if isinstance(item, str) and item.strip():
            claims.append({
                "claim_id": f"C{idx:02d}",
                "claim_text": item.strip(),
                "source_file": origin,
                "metadata": {},
            })
        elif isinstance(item, dict):
            cid = str(
                item.get("claim_id")
                or item.get("id")
                or item.get("qid")
                or item.get("key")
                or f"C{idx:02d}"
            ).strip()
            ctext = str(
                item.get("claim_text")
                or item.get("claim")
                or item.get("text")
                or item.get("statement")
                or item.get("question")
                or item.get("assertion")
                or ""
            ).strip()
            if not ctext:
                continue
            meta = {
                k: v
                for k, v in item.items()
                if k not in ("claim_id", "id", "qid", "key", "claim_text", "claim", "text", "statement", "question", "assertion")
            }
            claims.append({
                "claim_id": cid,
                "claim_text": ctext,
                "source_file": origin,
                "metadata": meta,
            })
    return claims


def _discover_claims(input_dir: pathlib.Path, case_obj: dict[str, Any], explicit_claims: pathlib.Path | None) -> tuple[list[dict[str, Any]], str]:
    candidates: list[pathlib.Path] = []
    if explicit_claims and explicit_claims.is_file():
        candidates.append(explicit_claims)
    for rel in ("claims-to-verify.json", "claims_to_verify.json", "claims.json"):
        p = input_dir / rel
        if p.is_file() and p not in candidates:
            candidates.append(p)
    for p in sorted(input_dir.rglob("*claim*.json")):
        if p.is_file() and p not in candidates:
            candidates.append(p)

    for cand in candidates:
        try:
            obj = read_json_strict(cand)
            parsed = _extract_claims_from_obj(obj, _safe_rel(cand, input_dir))
            if parsed:
                return parsed, _safe_rel(cand, input_dir)
        except Exception:
            try:
                obj = json.loads(cand.read_text(encoding="utf-8-sig"))
                parsed = _extract_claims_from_obj(obj, _safe_rel(cand, input_dir))
                if parsed:
                    return parsed, _safe_rel(cand, input_dir)
            except Exception:
                pass

    # Fallback: check case.json embedded claims
    if isinstance(case_obj, dict):
        parsed = _extract_claims_from_obj(case_obj, "case.json")
        if parsed:
            return parsed, "case.json"

    # Fallback: CSV/TSV claim lists
    for p in sorted(input_dir.rglob("*claim*.*")):
        if p.suffix.lower() in (".csv", ".tsv"):
            delim = "\t" if p.suffix.lower() == ".tsv" else ","
            rows = list(csv.DictReader(io.StringIO(p.read_text(encoding="utf-8-sig", errors="replace")), delimiter=delim))
            parsed = _extract_claims_from_obj(rows, _safe_rel(p, input_dir))
            if parsed:
                return parsed, _safe_rel(p, input_dir)

    return [], ""


def analyze_claim_surface(text: str) -> dict[str, Any]:
    nums = extract_numeric_tokens(text)
    units = [f"{m.group(1)} {m.group(2)}" for m in UNIT_PAIR_RE.finditer(text)]
    has_comp = bool(COMPOUND_RE.search(text)) or text.count(",") >= 3 or len(re.findall(r"[.!?。！？]", text)) >= 2
    has_neg = bool(NEGATION_RE.search(text))
    has_sig = bool(SIGNIFICANCE_RE.search(text))
    has_causal = bool(CAUSAL_RE.search(text))
    has_scope = bool(SCOPE_RE.search(text))
    has_up = bool(UP_COMP_RE.search(text))
    has_down = bool(DOWN_COMP_RE.search(text))
    dims = ["fact"]
    if has_up or has_down or nums:
        dims.append("comparison")
    if has_causal:
        dims.append("causal")
    if has_scope:
        dims.append("scope")
    return {
        "compound_flag": has_comp,
        "suggested_dimensions": dims,
        "numeric_tokens": nums,
        "numeric_units": units,
        "has_negation": has_neg,
        "has_significance": has_sig,
        "has_causal": has_causal,
        "has_scope": has_scope,
        "direction_hint": "both" if (has_up and has_down) else ("up" if has_up else ("down" if has_down else "neutral")),
    }


def _rank_candidates(claim_text: str, paragraphs: list[dict[str, Any]], df: dict[str, int], top_k: int = 5) -> list[dict[str, Any]]:
    if not paragraphs:
        return []
    q_toks = set(_tokenize(claim_text))
    q_nums = set(extract_numeric_tokens(claim_text))
    if not q_toks and not q_nums:
        return []
    n_docs = max(1, len(paragraphs))
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for idx, p in enumerate(paragraphs):
        p_toks = set(_tokenize(p["text"]))
        if not p_toks:
            continue
        ov = q_toks & p_toks
        if not ov:
            continue
        score = sum(math.log(1.0 + n_docs / (1.0 + df.get(t, 1))) for t in ov)
        p_nums = set(extract_numeric_tokens(p["text"]))
        num_ov = q_nums & p_nums
        if num_ov:
            score += 2.5 * len(num_ov)
        # Mild boost for Results / Tables / Abstract / Limitations
        sec_l = p["section"].lower()
        if any(k in sec_l for k in ("result", "table", "figure", "abstract", "limit", "discussion", "结果", "讨论", "局限")):
            score *= 1.08
        scored.append((round(score, 3), idx, p))

    scored.sort(key=lambda x: (-x[0], x[1]))
    # Enforce section/source diversity so abstract-vs-body or multi-source conflicts surface!
    selected: list[dict[str, Any]] = []
    seen_buckets: collections.Counter[tuple[str, str]] = collections.Counter()
    for sc, _, p in scored:
        bucket = (p["source_id"], p["section"])
        if len(selected) < top_k:
            if seen_buckets[bucket] < 2 or len(scored) <= top_k:
                seen_buckets[bucket] += 1
                selected.append({
                    "paragraph_id": p["paragraph_id"],
                    "source_id": p["source_id"],
                    "section": p["section"],
                    "page": p["page"],
                    "score": sc,
                    "snippet": p["text"][:520].replace("\n", " "),
                    "has_citations": bool(SECONDARY_CITE_RE.search(p["text"])),
                })
        if len(selected) >= top_k:
            break
    return selected


def _audit_unit_mismatch(claim_text: str, quote_text: str) -> list[str]:
    c_pairs = [(m.group(1).replace(",", ""), m.group(2)) for m in UNIT_PAIR_RE.finditer(claim_text)]
    q_pairs = [(m.group(1).replace(",", ""), m.group(2)) for m in UNIT_PAIR_RE.finditer(quote_text)]
    issues: list[str] = []
    for c_num, c_u in c_pairs:
        c_fam = UNIT_FAMILY.get(c_u)
        if not c_fam:
            continue
        for q_num, q_u in q_pairs:
            q_fam = UNIT_FAMILY.get(q_u)
            if not q_fam:
                continue
            if c_num == q_num and c_fam[0] == q_fam[0] and abs(c_fam[1] - q_fam[1]) > 1e-12:
                issues.append(f"same numeral {c_num} with mismatched scale unit: claim '{c_u}' vs quote '{q_u}'")
    return issues


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj: dict[str, Any] = {}
    if case_path.is_file():
        case_obj = read_json_strict(case_path)

    explicit_claims = pathlib.Path(args.claims) if args.claims else None
    claims, claims_origin = _discover_claims(input_dir, case_obj, explicit_claims)

    # Scan all files under input_dir (depth <= 4)
    inventory: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    runtime_alerts: list[str] = []
    seen_paths: set[pathlib.Path] = set()

    extra_mats = [pathlib.Path(m) for m in (args.material or [])]
    all_files: list[pathlib.Path] = []
    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file():
                rel_parts = p.relative_to(input_dir).parts
                if len(rel_parts) <= 4:
                    all_files.append(p)
    for mp in extra_mats:
        if mp.is_file() and mp.resolve() not in {x.resolve() for x in all_files}:
            all_files.append(mp)

    for p in all_files:
        rp = p.resolve()
        if rp in seen_paths:
            continue
        seen_paths.add(rp)
        rel = _safe_rel(p, input_dir)
        is_meta = p.name.lower() in SKIP_META_FILENAMES or rel == claims_origin
        role = "claims_input" if rel == claims_origin else ("metadata" if is_meta else "source_material")
        item = {
            "file": rel,
            "role": role,
            "ext": p.suffix.lower(),
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
            "paragraph_count": 0,
        }
        if role == "source_material":
            ps = _extract_source_paragraphs(p, rel, runtime_alerts)
            item["paragraph_count"] = len(ps)
            paragraphs.extend(ps)
        inventory.append(item)

    if not claims:
        runtime_alerts.append("No claims found in /input/claims-to-verify.json or case.json; inspect /input/task.md manually.")
    if not paragraphs:
        runtime_alerts.append("No readable source paragraphs extracted from /input/; check file formats or scanned PDFs.")

    # Compute document frequency for candidate retrieval
    df: dict[str, int] = collections.Counter()
    for p in paragraphs:
        for t in set(_tokenize(p["text"])):
            df[t] += 1

    analyzed_claims: list[dict[str, Any]] = []
    for cl in claims:
        surf = analyze_claim_surface(cl["claim_text"])
        cands = _rank_candidates(cl["claim_text"], paragraphs, df, top_k=5)
        analyzed_claims.append({**cl, "surface": surf, "candidates": cands})

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    contract_summary = {
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "claims_origin": claims_origin,
        "claims_count": len(analyzed_claims),
        "source_files": [x["file"] for x in inventory if x["role"] == "source_material"],
        "paragraph_count": len(paragraphs),
        "status_enum": status_enum,
        "required_fields": list(contract.get("required") or []),
        "contract_keys": list((contract.get("properties") or contract).keys()) if isinstance(contract, dict) else [],
        "additionalProperties": contract.get("additionalProperties") if isinstance(contract, dict) else None,
        "runtime_alerts": runtime_alerts,
    }

    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": contract_summary["case_id"],
        "claims_origin": claims_origin,
        "inventory": inventory,
        "claims": analyzed_claims,
        "paragraphs": paragraphs,
        "runtime_alerts": runtime_alerts,
    })
    write_json_lf(work_dir / "contract-summary.json", contract_summary)

    # Pre-populate verify-spec.starter.json with exact claim IDs & texts
    starter_claims = []
    for cl in analyzed_claims:
        top_c = cl["candidates"][0] if cl["candidates"] else None
        sub_stub = []
        if cl["surface"]["compound_flag"]:
            for di, dim in enumerate(cl["surface"]["suggested_dimensions"][:2], start=1):
                sub_stub.append({
                    "sub_claim_id": f"{cl['claim_id']}.{di}",
                    "dimension": dim,
                    "text": "TODO: atomic sub-claim preserving comparator/negation/scope",
                    "verdict": "insufficient_evidence",
                    "evidence": [
                        {
                            "source_id": top_c["source_id"] if top_c else "",
                            "paragraph_id": top_c["paragraph_id"] if top_c else "",
                            "location": f"{top_c['section']}" + (f", p.{top_c['page']}" if top_c and top_c["page"] else "") if top_c else "",
                            "quote": "",
                            "stance": "context",
                        }
                    ],
                    "rationale": "TODO",
                })
        starter_claims.append({
            "claim_id": cl["claim_id"],
            "claim_text": cl["claim_text"],
            "verdict": "insufficient_evidence",
            "rationale": "TODO: cite full source context; distinguish topic-related vs entailment; never mark unsupported extrapolation as contradicted.",
            "sub_claims": sub_stub,
            "evidence": [
                {
                    "source_id": top_c["source_id"] if top_c else "",
                    "paragraph_id": top_c["paragraph_id"] if top_c else "",
                    "location": f"{top_c['section']}" + (f", p.{top_c['page']}" if top_c and top_c["page"] else "") if top_c else "",
                    "quote": "",
                    "stance": "context",
                    "secondary_citation": False,
                }
            ],
            "conflicting_sources": [],
            "scope_and_limitations": [],
            "citation_check_note": "",
        })

    starter_spec = {
        "case_id": contract_summary["case_id"],
        "status": "answered",
        "executive_summary": "TODO: concise overall synthesis of verified claims, key contradictions, conflicts, and evidence gaps.",
        "claims": starter_claims,
        "uncertainties": {
            "source_gap": [],
            "conflicting_evidence": [],
            "human_confirmation_needed": [],
            "runtime_blocked": list(runtime_alerts),
        },
        "change_log": [
            {"step": "init", "detail": f"Indexed {len(paragraphs)} paragraphs across {len(contract_summary['source_files'])} source file(s) and {len(analyzed_claims)} audit claim(s)."}
        ],
    }
    write_json_lf(work_dir / "verify-spec.starter.json", starter_spec)

    # Write un-truncated case-brief.md with candidate evidence leads
    brief = [
        f"# Claim Verification Case Brief — `{contract_summary['case_id']}`",
        "",
        f"- **Claims Input**: `{claims_origin or 'NONE_FOUND'}` (**{len(analyzed_claims)}** claims; treat as audit questions, NOT facts)",
        f"- **Source Files**: `{len(contract_summary['source_files'])}` files, **{len(paragraphs)}** indexed paragraphs",
        f"- **Contract Status Enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
        f"- **Contract Keys**: `{contract_summary['contract_keys']}`",
        "",
    ]
    if runtime_alerts:
        brief.append("## Runtime Alerts")
        for al in runtime_alerts:
            brief.append(f"- [ALERT] {al}")
        brief.append("")

    brief.append("## Source Inventory")
    for it in inventory:
        brief.append(f"- `{it['file']}` (`{it['role']}`, {it['bytes']} B, {it['paragraph_count']} paragraphs, sha256=`{it['sha256'][:12]}`)")
    brief.append("")

    brief.append("## Audit Claims & Top Candidate Evidence Leads")
    for cl in analyzed_claims:
        sf = cl["surface"]
        flags = []
        if sf["compound_flag"]:
            flags.append("COMPOUND→SPLIT")
        if sf["has_negation"]:
            flags.append("NEGATION")
        if sf["has_significance"]:
            flags.append("SIGNIFICANCE")
        if sf["direction_hint"] != "neutral":
            flags.append(f"DIR:{sf['direction_hint']}")
        if sf["has_causal"]:
            flags.append("CAUSAL")
        if sf["has_scope"]:
            flags.append("SCOPE")
        if sf["numeric_tokens"]:
            flags.append(f"NUMS:{','.join(sf['numeric_tokens'][:6])}")
        brief.append(f"### `{cl['claim_id']}` {'[' + ' | '.join(flags) + ']' if flags else ''}")
        brief.append(f"> {cl['claim_text']}")
        if cl["metadata"]:
            brief.append(f"- Metadata: `{json.dumps(cl['metadata'], ensure_ascii=False)[:800]}`")
        brief.append(f"- Suggested sub-claim dimensions: `{sf['suggested_dimensions']}`")
        if cl["candidates"]:
            brief.append("- Top candidate paragraphs:")
            for c in cl["candidates"]:
                pg = f" p.{c['page']}" if c["page"] else ""
                ctag = " [CITES]" if c.get("has_citations") else ""
                brief.append(f"  - `{c['paragraph_id']}` ({c['section']}{pg}, score={c['score']}){ctag}: {c['snippet']}")
        else:
            brief.append("- Top candidate paragraphs: *(none matched lexically — inspect full source files carefully)*")
        brief.append("")

    # Highlight Abstract / Table / Figure / Limitations paragraphs to prevent Abstract-vs-Body misses
    key_secs = [
        p for p in paragraphs
        if any(k in p["section"].lower() for k in ("abstract", "table", "figure", "limit", "discussion", "conclusion", "摘要", "表", "图", "局限", "讨论"))
    ]
    if key_secs:
        brief.append("## Key Context Sections Map (Abstract / Tables / Figures / Limitations)")
        for kp in key_secs[:25]:
            pg = f" p.{kp['page']}" if kp["page"] else ""
            brief.append(f"- `{kp['paragraph_id']}` ({kp['section']}{pg}): {kp['text'][:240].replace(chr(10), ' ')}")
        brief.append("")

    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Write full-context indexed corpus-digest.md (up to 36 KB) for 1-read complete-context auditing
    digest_lines = [f"# Full-Context Indexed Source Digest — `{contract_summary['case_id']}`", ""]
    used_chars = 0
    truncated = False
    for p in paragraphs:
        pg = f" | p.{p['page']}" if p["page"] else ""
        ctag = " | [HAS_CITATIONS]" if SECONDARY_CITE_RE.search(p["text"]) else ""
        chunk = f"### `{p['paragraph_id']}` ({p['section']}{pg}{ctag})\n{p['text']}\n\n"
        if used_chars + len(chunk) > 36000:
            truncated = True
            break
        digest_lines.append(chunk)
        used_chars += len(chunk)
    if truncated:
        digest_lines.append("*(Digest capped at 36 KB; read remaining source files directly under /input/.)*")
    write_text_lf(work_dir / "corpus-digest.md", "".join(digest_lines))

    # Honest non-overwriting early partial checkpoint
    ckpt_payload = adapt_result_to_contract({
        "case_id": contract_summary["case_id"],
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early init checkpoint: indexed {len(analyzed_claims)} audit claims and {len(paragraphs)} source paragraphs; verification pending.",
        "claims": [{"claim_id": c["claim_id"], "claim_text": c["claim_text"], "verdict": "insufficient_evidence", "rationale": "Pending build verification."} for c in analyzed_claims],
        "sources": [{"source_id": it["file"], "sha256": it["sha256"]} for it in inventory if it["role"] == "source_material"],
        "uncertainties": {"source_gap": ["Verification not yet finalized."], "runtime_blocked": list(runtime_alerts)},
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
        "artifacts": ["result.json"],
        "change_log": starter_spec["change_log"],
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)

    print(f"=== claim-evidence-verifier init (v{ENGINE_VERSION}) ===")
    print(f"case_id={contract_summary['case_id']} | claims={len(analyzed_claims)} ({claims_origin or 'none'}) | sources={len(contract_summary['source_files'])} | paragraphs={len(paragraphs)}")
    print(f"compound_claims={sum(1 for c in analyzed_claims if c['surface']['compound_flag'])} | early_checkpoint_written={ckpt_written} | alerts={len(runtime_alerts)}")
    for al in runtime_alerts[:6]:
        print(f"  [ALERT] {al}")
    print(f"next: read {work_dir / 'case-brief.md'} and full source files, write {work_dir / 'verify-spec.json'}, then run `build`.")
    return 0


def _normalize_verdict(raw: Any) -> tuple[str, bool]:
    s = re.sub(r"[\s-]+", "_", str(raw or "").strip().lower())
    if s in ALLOWED_VERDICTS:
        return s, True
    if s in VERDICT_ALIASES:
        return VERDICT_ALIASES[s], False
    return "insufficient_evidence", False


def _build_grounder(paragraphs: list[dict[str, Any]]):
    by_pid = {p["paragraph_id"]: p for p in paragraphs}
    by_src: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for p in paragraphs:
        by_src[p["source_id"]].append(p)
        by_src[pathlib.Path(p["source_id"]).name].append(p)

    def ground(quote: str, source_id: str = "", paragraph_id: str = "") -> dict[str, Any]:
        q = (quote or "").strip()
        if not q:
            return {"matched": False, "level": None, "snapped_quote": "", "matched_paragraph_id": "", "suggested_paragraph_id": ""}
        if paragraph_id and paragraph_id in by_pid:
            res = snap_quote_5level(q, by_pid[paragraph_id]["text"])
            if res["matched"]:
                return {"matched": True, "level": res["level"], "snapped_quote": res["snapped_quote"] or q, "matched_paragraph_id": paragraph_id, "suggested_paragraph_id": ""}
        # Search declared source first, then entire corpus
        pool = by_src.get(source_id) or by_src.get(pathlib.Path(source_id).name) or []
        for p in pool:
            res = snap_quote_5level(q, p["text"])
            if res["matched"]:
                return {"matched": True, "level": res["level"], "snapped_quote": res["snapped_quote"] or q, "matched_paragraph_id": p["paragraph_id"], "suggested_paragraph_id": ""}
        for p in paragraphs:
            res = snap_quote_5level(q, p["text"])
            if res["matched"]:
                return {"matched": True, "level": res["level"], "snapped_quote": res["snapped_quote"] or q, "matched_paragraph_id": p["paragraph_id"], "suggested_paragraph_id": ""}
        # Suggest closest paragraph by token overlap to speed repair
        q_toks = set(_tokenize(q))
        best_pid, best_ov = "", 0.0
        if q_toks:
            for p in paragraphs:
                pt = set(_tokenize(p["text"]))
                ov = len(q_toks & pt) / max(1, len(q_toks))
                if ov > best_ov:
                    best_ov, best_pid = ov, p["paragraph_id"]
        return {"matched": False, "level": None, "snapped_quote": q, "matched_paragraph_id": "", "suggested_paragraph_id": best_pid if best_ov >= 0.25 else ""}

    return ground


def _check_polarity_and_extrapolation(
    claim_text: str,
    verdict: str,
    rationale: str,
    ev_items: list[dict[str, Any]],
    warnings: list[str],
    counters: dict[str, int],
    label: str,
) -> None:
    surf = analyze_claim_surface(claim_text)
    quotes_joined = " ".join(str(e.get("quote") or "") for e in ev_items if str(e.get("quote") or "").strip())

    # 1. Unsupported extrapolation vs contradicted guard (Organizer v2 explicit rule)
    if verdict == "contradicted":
        has_contra_stance = any(str(e.get("stance") or "").lower() in ("contradicts", "contradicted", "refutes") and str(e.get("quote") or "").strip() for e in ev_items)
        if EXTRAPOLATION_RATIONALE_RE.search(rationale) and not EXPLICIT_REFUTE_RE.search(rationale) and not has_contra_stance:
            counters["extrapolation_as_contradicted"] += 1
            warnings.append(f"[{label}] verdict='contradicted' but rationale sounds like missing/untested extrapolation; unsupported extrapolation should be 'insufficient_evidence' or 'partially_supported', NOT 'contradicted'.")

    # 2. Negation / non-significance flip guard on supported verdict
    if verdict == "supported" and quotes_joined:
        if not surf["has_negation"] and NULL_EFFECT_QUOTE_RE.search(quotes_joined):
            counters["polarity_or_negation_flips"] += 1
            warnings.append(f"[{label}] verdict='supported' for positive claim, but quoted evidence contains null/non-significant language.")
        # Direction reversal guard
        q_up = bool(UP_COMP_RE.search(quotes_joined))
        q_down = bool(DOWN_COMP_RE.search(quotes_joined))
        if surf["direction_hint"] == "up" and q_down and not q_up:
            counters["polarity_or_negation_flips"] += 1
            warnings.append(f"[{label}] verdict='supported' for upward comparator claim, but quoted evidence indicates downward direction.")
        elif surf["direction_hint"] == "down" and q_up and not q_down:
            counters["polarity_or_negation_flips"] += 1
            warnings.append(f"[{label}] verdict='supported' for downward comparator claim, but quoted evidence indicates upward direction.")
        # Unit scale drift guard
        for u_msg in _audit_unit_mismatch(claim_text, quotes_joined):
            counters["unit_drifts"] += 1
            warnings.append(f"[{label}] {u_msg}.")
        # Numeric claim-vs-evidence grounding guard (ignore p-value thresholds satisfied by smaller exact p)
        c_pvals = {m.group(1) for m in P_VAL_NUM_RE.finditer(claim_text)}
        q_has_exact_p = bool(P_VAL_NUM_RE.search(quotes_joined))
        q_nums = set(extract_numeric_tokens(quotes_joined))
        missing_nums = []
        for n in surf["numeric_tokens"]:
            if n in q_nums:
                continue
            if n in c_pvals and q_has_exact_p:
                continue
            if len(n) == 4 and n.startswith(("19", "20")):
                continue
            missing_nums.append(n)
        if missing_nums:
            counters["numeric_claim_evidence_gaps"] += 1
            warnings.append(f"[{label}] verdict='supported' cites numeral(s) {missing_nums[:5]} not found verbatim in grounded evidence quote(s); verify exact value or qualify verdict.")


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

    answer_md = ""
    if args.answer_file and pathlib.Path(args.answer_file).is_file():
        answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace")

    paragraphs: list[dict[str, Any]] = list(m_index.get("paragraphs") or [])
    expected_claims_map = {str(c["claim_id"]): c for c in (m_index.get("claims") or []) if isinstance(c, dict) and c.get("claim_id")}
    ground = _build_grounder(paragraphs)

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}
    counters = {
        "claims_total": 0,
        "subclaims_total": 0,
        "quotes_total": 0,
        "quotes_grounded": 0,
        "invalid_verdicts": 0,
        "aggregation_mismatches": 0,
        "extrapolation_as_contradicted": 0,
        "polarity_or_negation_flips": 0,
        "unit_drifts": 0,
        "numeric_claim_evidence_gaps": 0,
        "conflict_rule_issues": 0,
        "secondary_citation_unverified": 0,
        "missing_expected_claims": 0,
        "duplicate_claim_ids": 0,
    }

    spec_claims = list(spec.get("claims") or [])
    if not spec_claims:
        errors.append("spec['claims'] is empty; at least one verified claim entry is required.")

    seen_cids: set[str] = set()
    normalized_claims: list[dict[str, Any]] = []
    claim_csv_rows: list[dict[str, Any]] = []
    sub_csv_rows: list[dict[str, Any]] = []
    conflict_records: list[dict[str, Any]] = []
    limit_records: list[dict[str, Any]] = []
    verdict_counts: collections.Counter[str] = collections.Counter()

    for idx, cl in enumerate(spec_claims, start=1):
        cid = str(cl.get("claim_id") or f"C{idx:02d}").strip()
        if cid in seen_cids:
            counters["duplicate_claim_ids"] += 1
            warnings.append(f"[{cid}] duplicate claim_id in spec.")
        seen_cids.add(cid)
        counters["claims_total"] += 1

        exp_c = expected_claims_map.get(cid)
        ctext = str(cl.get("claim_text") or (exp_c["claim_text"] if exp_c else "")).strip()
        verdict, exact_v = _normalize_verdict(cl.get("verdict"))
        if not exact_v:
            counters["invalid_verdicts"] += 1
            warnings.append(f"[{cid}] non-canonical verdict {cl.get('verdict')!r} normalized to {verdict!r}.")
        verdict_counts[verdict] += 1
        rationale = str(cl.get("rationale") or "").strip()
        if not rationale or rationale.startswith("TODO"):
            warnings.append(f"[{cid}] missing or placeholder rationale.")

        # Process direct evidence items
        norm_ev: list[dict[str, Any]] = []
        for ei, ev in enumerate(list(cl.get("evidence") or []), start=1):
            if not isinstance(ev, dict):
                continue
            qt = str(ev.get("quote") or "").strip()
            sid = str(ev.get("source_id") or "").strip()
            pid = str(ev.get("paragraph_id") or "").strip()
            loc = str(ev.get("location") or "").strip()
            stance = str(ev.get("stance") or "context").strip().lower()
            is_sec = bool(ev.get("secondary_citation", False))
            g = ground(qt, sid, pid) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_paragraph_id": "", "suggested_paragraph_id": ""}
            if qt:
                counters["quotes_total"] += 1
                if g["matched"]:
                    counters["quotes_grounded"] += 1
                elif paragraphs:
                    hint = f" (try {g['suggested_paragraph_id']})" if g["suggested_paragraph_id"] else ""
                    warnings.append(f"[{cid}] evidence #{ei} quote ungrounded: {qt[:60]!r}{hint}")
            norm_ev.append({
                "source_id": sid,
                "paragraph_id": g["matched_paragraph_id"] or pid,
                "location": loc,
                "quote": g["snapped_quote"] if g["matched"] else qt,
                "stance": stance,
                "secondary_citation": is_sec,
                "quote_verified": g["matched"],
                "match_level": g["level"] or "",
            })

        # Process sub-claims
        norm_subs: list[dict[str, Any]] = []
        sub_verdicts: list[str] = []
        for si, sc in enumerate(list(cl.get("sub_claims") or []), start=1):
            if not isinstance(sc, dict):
                continue
            counters["subclaims_total"] += 1
            scid = str(sc.get("sub_claim_id") or f"{cid}.{si}").strip()
            dim = str(sc.get("dimension") or "fact").strip().lower()
            if dim not in ALLOWED_DIMENSIONS:
                warnings.append(f"[{scid}] non-standard sub-claim dimension {dim!r} (expected one of {ALLOWED_DIMENSIONS}).")
            stext = str(sc.get("text") or sc.get("claim_text") or "").strip()
            sv, sv_exact = _normalize_verdict(sc.get("verdict"))
            if not sv_exact:
                counters["invalid_verdicts"] += 1
                warnings.append(f"[{scid}] non-canonical sub-claim verdict {sc.get('verdict')!r} normalized to {sv!r}.")
            sub_verdicts.append(sv)
            srat = str(sc.get("rationale") or "").strip()

            sub_evs: list[dict[str, Any]] = []
            for sei, sev in enumerate(list(sc.get("evidence") or []), start=1):
                if not isinstance(sev, dict):
                    continue
                qt = str(sev.get("quote") or "").strip()
                sid = str(sev.get("source_id") or "").strip()
                pid = str(sev.get("paragraph_id") or "").strip()
                loc = str(sev.get("location") or "").strip()
                stance = str(sev.get("stance") or "context").strip().lower()
                g = ground(qt, sid, pid) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_paragraph_id": "", "suggested_paragraph_id": ""}
                if qt:
                    counters["quotes_total"] += 1
                    if g["matched"]:
                        counters["quotes_grounded"] += 1
                    elif paragraphs:
                        hint = f" (try {g['suggested_paragraph_id']})" if g["suggested_paragraph_id"] else ""
                        warnings.append(f"[{scid}] evidence #{sei} quote ungrounded: {qt[:60]!r}{hint}")
                sub_evs.append({
                    "source_id": sid,
                    "paragraph_id": g["matched_paragraph_id"] or pid,
                    "location": loc,
                    "quote": g["snapped_quote"] if g["matched"] else qt,
                    "stance": stance,
                    "quote_verified": g["matched"],
                    "match_level": g["level"] or "",
                })
            _check_polarity_and_extrapolation(stext or ctext, sv, srat, sub_evs or norm_ev, warnings, counters, scid)
            norm_subs.append({
                "sub_claim_id": scid,
                "dimension": dim,
                "text": stext,
                "verdict": sv,
                "evidence": sub_evs,
                "rationale": srat,
            })
            first_ev = sub_evs[0] if sub_evs else {}
            sub_csv_rows.append({
                "parent_claim_id": cid,
                "sub_claim_id": scid,
                "dimension": dim,
                "sub_claim_text": stext,
                "verdict": sv,
                "source_id": first_ev.get("source_id", ""),
                "location": first_ev.get("location", ""),
                "paragraph_id": first_ev.get("paragraph_id", ""),
                "quote": first_ev.get("quote", ""),
                "quote_verified": first_ev.get("quote_verified", False),
                "rationale": srat,
            })

        # Compound claim split check & parent-subclaim aggregation rule
        if exp_c and exp_c.get("surface", {}).get("compound_flag") and not norm_subs:
            warnings.append(f"[{cid}] flagged as compound claim in init, but sub_claims[] is empty; consider splitting into atomic sub-claims.")
        if sub_verdicts:
            sv_set = set(sub_verdicts)
            if "contradicted" in sv_set and verdict == "supported":
                counters["aggregation_mismatches"] += 1
                warnings.append(f"[{cid}] parent verdict='supported' violates sub-claim aggregation (at least one sub-claim is 'contradicted').")
            elif sv_set == {"insufficient_evidence"} and verdict != "insufficient_evidence":
                counters["aggregation_mismatches"] += 1
                warnings.append(f"[{cid}] all sub-claims are 'insufficient_evidence', so parent verdict should be 'insufficient_evidence' (got {verdict!r}).")
            elif "supported" in sv_set and (sv_set - {"supported"}) and verdict == "supported":
                counters["aggregation_mismatches"] += 1
                warnings.append(f"[{cid}] sub-claims have mixed verdicts {sorted(sv_set)}, so parent verdict cannot be unqualified 'supported' (use 'partially_supported' or 'contradicted').")

        # Process conflicting sources (both locations + quotes required + qualified verdict)
        norm_conflicts: list[dict[str, Any]] = []
        for cfi, cf in enumerate(list(cl.get("conflicting_sources") or []), start=1):
            if not isinstance(cf, dict):
                continue
            sa = cf.get("source_a") if isinstance(cf.get("source_a"), dict) else {}
            sb = cf.get("source_b") if isinstance(cf.get("source_b"), dict) else {}
            ga = ground(str(sa.get("quote") or ""), str(sa.get("source_id") or ""), str(sa.get("paragraph_id") or ""))
            gb = ground(str(sb.get("quote") or ""), str(sb.get("source_id") or ""), str(sb.get("paragraph_id") or ""))
            for tag, side, gg in (("source_a", sa, ga), ("source_b", sb, gb)):
                qt = str(side.get("quote") or "").strip()
                if qt:
                    counters["quotes_total"] += 1
                    if gg["matched"]:
                        counters["quotes_grounded"] += 1
                    elif paragraphs:
                        warnings.append(f"[{cid}] conflict #{cfi} {tag} quote ungrounded: {qt[:50]!r}")
                if not str(side.get("location") or side.get("paragraph_id") or "").strip() or not qt:
                    counters["conflict_rule_issues"] += 1
                    warnings.append(f"[{cid}] conflict #{cfi} missing {tag} location or verbatim quote (conflicting sources require BOTH locations & quotes).")
            c_rec = {
                "claim_id": cid,
                "summary": str(cf.get("summary") or cf.get("conflict_summary") or "").strip(),
                "source_a": {**sa, "quote_verified": ga["matched"], "match_level": ga["level"] or ""},
                "source_b": {**sb, "quote_verified": gb["matched"], "match_level": gb["level"] or ""},
            }
            norm_conflicts.append(c_rec)
            conflict_records.append(c_rec)

        all_ev_for_claim = norm_ev + [e for s in norm_subs for e in s["evidence"]]
        stances_present = {e.get("stance") for e in all_ev_for_claim if e.get("quote")}
        has_conflict = bool(norm_conflicts) or ("supports" in stances_present and "contradicts" in stances_present)
        if has_conflict and verdict == "supported":
            counters["conflict_rule_issues"] += 1
            warnings.append(f"[{cid}] conflicting sources detected, yet verdict is unqualified 'supported' (must be qualified: 'partially_supported' or 'contradicted').")

        # Require concrete verbatim evidence for supported/contradicted
        nonempty_quotes = [e for e in all_ev_for_claim if str(e.get("quote") or "").strip()]
        if verdict in ("supported", "contradicted") and not nonempty_quotes:
            warnings.append(f"[{cid}] verdict={verdict!r} has 0 verbatim evidence quotes.")
        if verdict == "supported" and nonempty_quotes and all(bool(e.get("secondary_citation")) for e in norm_ev if e.get("quote")):
            counters["secondary_citation_unverified"] += 1
            warnings.append(f"[{cid}] verdict='supported' relies solely on unverified secondary_citation(s); verify primary source or downgrade to 'partially_supported'/'insufficient_evidence'.")

        _check_polarity_and_extrapolation(ctext, verdict, rationale, all_ev_for_claim, warnings, counters, cid)

        scope_lims = [str(x).strip() for x in (cl.get("scope_and_limitations") or []) if str(x).strip()]
        if scope_lims:
            limit_records.append({"claim_id": cid, "verdict": verdict, "limitations": scope_lims})

        norm_cl = {
            "claim_id": cid,
            "claim_text": ctext,
            "verdict": verdict,
            "rationale": rationale,
            "sub_claims": norm_subs,
            "evidence": norm_ev,
            "conflicting_sources": norm_conflicts,
            "scope_and_limitations": scope_lims,
            "citation_check_note": str(cl.get("citation_check_note") or "").strip(),
        }
        normalized_claims.append(norm_cl)

        primary_ev = nonempty_quotes[0] if nonempty_quotes else {}
        claim_csv_rows.append({
            "claim_id": cid,
            "claim_text": ctext,
            "verdict": verdict,
            "sub_claims_count": len(norm_subs),
            "evidence_count": len(nonempty_quotes),
            "grounded_quotes": sum(1 for e in nonempty_quotes if e.get("quote_verified")),
            "primary_source_id": primary_ev.get("source_id", ""),
            "primary_location": primary_ev.get("location", ""),
            "primary_quote": primary_ev.get("quote", ""),
            "has_conflict": has_conflict,
            "scope_and_limitations": " ; ".join(scope_lims),
            "rationale": rationale,
        })

    # 100% claim coverage guard against /input/claims-to-verify.json
    missing_cids = [cid for cid in expected_claims_map if cid not in seen_cids]
    counters["missing_expected_claims"] = len(missing_cids)
    if missing_cids:
        warnings.append(f"Missing {len(missing_cids)} expected audit claim(s) from claims-to-verify.json: {missing_cids}")

    # 10 deterministic check statuses
    checks["claim_coverage_100pct"] = "PASS" if (counters["missing_expected_claims"] == 0 and counters["duplicate_claim_ids"] == 0 and counters["claims_total"] > 0) else "WARN"
    checks["verdict_enum_4level"] = "PASS" if counters["invalid_verdicts"] == 0 else "WARN"
    checks["subclaim_aggregation_consistency"] = "PASS" if counters["aggregation_mismatches"] == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or counters["quotes_grounded"] == counters["quotes_total"]) else "WARN"
    checks["extrapolation_not_contradicted"] = "PASS" if counters["extrapolation_as_contradicted"] == 0 else "WARN"
    checks["negation_comparator_polarity"] = "PASS" if counters["polarity_or_negation_flips"] == 0 else "WARN"
    checks["unit_scale_fidelity"] = "PASS" if counters["unit_drifts"] == 0 else "WARN"
    checks["numeric_evidence_match"] = "PASS" if counters["numeric_claim_evidence_gaps"] == 0 else "WARN"
    checks["dual_source_conflict_rule"] = "PASS" if counters["conflict_rule_issues"] == 0 else "WARN"
    checks["secondary_citation_guard"] = "PASS" if counters["secondary_citation_unverified"] == 0 else "WARN"

    # Write CSV artifacts
    _write_csv_lf(output_dir / "evidence-cards.csv", [
        "claim_id", "claim_text", "verdict", "sub_claims_count", "evidence_count",
        "grounded_quotes", "primary_source_id", "primary_location", "primary_quote",
        "has_conflict", "scope_and_limitations", "rationale",
    ], claim_csv_rows)
    _write_csv_lf(output_dir / "subclaims-audit.csv", [
        "parent_claim_id", "sub_claim_id", "dimension", "sub_claim_text", "verdict",
        "source_id", "location", "paragraph_id", "quote", "quote_verified", "rationale",
    ], sub_csv_rows)

    # Write conflicts-and-limits.md
    cl_lines = [
        f"# Source Conflicts & Scope Limitations — `{case_obj.get('case_id', spec.get('case_id', 'UNKNOWN_CASE'))}`",
        "",
        "## Multi-Source Conflicts (Both Locations & Verbatim Quotes)",
        "",
    ]
    if conflict_records:
        for i, cr in enumerate(conflict_records, start=1):
            sa, sb = cr["source_a"], cr["source_b"]
            cl_lines.extend([
                f"### Conflict {i} — Claim `{cr['claim_id']}`",
                f"- **Summary**: {cr['summary'] or 'Discrepant findings across sources.'}",
                f"- **Source A**: `{sa.get('source_id', '')}` ({sa.get('location', '')} / `{sa.get('paragraph_id', '')}`, verified=`{sa.get('quote_verified')}`)",
                f"  > {sa.get('quote', '')}",
                f"- **Source B**: `{sb.get('source_id', '')}` ({sb.get('location', '')} / `{sb.get('paragraph_id', '')}`, verified=`{sb.get('quote_verified')}`)",
                f"  > {sb.get('quote', '')}",
                "",
            ])
    else:
        cl_lines.append("- No direct cross-source conflicts flagged in this case.\n")

    cl_lines.extend(["## Sample, Scope & Evidence Limitations", ""])
    if limit_records:
        for lr in limit_records:
            cl_lines.append(f"- **`{lr['claim_id']}`** (`{lr['verdict']}`): " + "; ".join(lr["limitations"]))
    else:
        cl_lines.append("- No explicit scope limitations recorded beyond claim-level rationales.")
    write_text_lf(output_dir / "conflicts-and-limits.md", "\n".join(cl_lines))

    # Write scannable verification-report.md (Evidence Cards)
    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or f"Audited {counters['claims_total']} claim(s) against literature corpus.").strip()
    rep = [
        f"# Literature Evidence Verification Report — `{cid_str}`",
        "",
        f"- **Audited Claims**: `{counters['claims_total']}` | **Sub-claims**: `{counters['subclaims_total']}` | **Grounded Quotes**: `{counters['quotes_grounded']}/{counters['quotes_total']}`",
        f"- **Verdict Breakdown**: `supported={verdict_counts['supported']}`, `partially_supported={verdict_counts['partially_supported']}`, `contradicted={verdict_counts['contradicted']}`, `insufficient_evidence={verdict_counts['insufficient_evidence']}`",
        "",
        "## Executive Summary",
        "",
        exec_sum,
        "",
        "## Verdict Overview",
        "",
        "| Claim ID | Verdict | Sub-claims | Grounded Quotes | Conflict | Key Rationale |",
        "|---|---|---:|---:|---|---|",
    ]
    for row in claim_csv_rows:
        short_r = row["rationale"][:110].replace("|", "/")
        rep.append(f"| `{row['claim_id']}` | **`{row['verdict']}`** | {row['sub_claims_count']} | {row['grounded_quotes']}/{row['evidence_count']} | {'Yes' if row['has_conflict'] else 'No'} | {short_r} |")
    rep.extend(["", "## Detailed Evidence Cards", ""])
    for cl in normalized_claims:
        rep.extend([
            f"### Card `{cl['claim_id']}` — Verdict: `{cl['verdict']}`",
            f"- **Claim**: {cl['claim_text']}",
            f"- **Rationale**: {cl['rationale']}",
        ])
        if cl["sub_claims"]:
            rep.append("- **Sub-claim Decomposition**:")
            for sc in cl["sub_claims"]:
                rep.append(f"  - `{sc['sub_claim_id']}` [`{sc['dimension']}`] → **`{sc['verdict']}`**: {sc['text']}")
                for ev in sc["evidence"]:
                    if ev.get("quote"):
                        rep.append(f"    - Loc: `{ev['source_id']}` | `{ev['location']}` (`{ev['paragraph_id']}`, verified=`{ev['quote_verified']}`): \"{ev['quote']}\"")
                if sc["rationale"]:
                    rep.append(f"    - Why: {sc['rationale']}")
        if cl["evidence"]:
            rep.append("- **Direct Evidence Anchors**:")
            for ev in cl["evidence"]:
                if ev.get("quote"):
                    sec_tag = " [SECONDARY CITATION]" if ev.get("secondary_citation") else ""
                    rep.append(f"  - `{ev['source_id']}` | `{ev['location']}` (`{ev['paragraph_id']}`, stance=`{ev['stance']}`, verified=`{ev['quote_verified']}`){sec_tag}: \"{ev['quote']}\"")
        if cl["conflicting_sources"]:
            rep.append(f"- **Conflicts**: {len(cl['conflicting_sources'])} documented in `conflicts-and-limits.md`.")
        if cl["scope_and_limitations"]:
            rep.append("- **Scope & Limitations**: " + "; ".join(cl["scope_and_limitations"]))
        if cl["citation_check_note"]:
            rep.append(f"- **Citation / Cross-section Check**: {cl['citation_check_note']}")
        rep.append("")
    if answer_md.strip():
        rep.extend(["## Additional Reviewer Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "verification-report.md", "\n".join(rep))

    # Independent 1-page verification chain checklist
    chk_lines = [
        f"# Independent Evidence Audit Checklist — `{cid_str}`",
        "",
        "| Claim | Sub-claims | Verdict | Source & Location | Match Level | Verbatim Quote (Excerpt) | Limits / Conflict |",
        "|---|---:|---|---|---|---|---|",
    ]
    for cl in normalized_claims:
        all_e = [e for e in (cl["evidence"] + [se for s in cl["sub_claims"] for se in s["evidence"]]) if e.get("quote")]
        e0 = all_e[0] if all_e else {}
        lim = "; ".join(cl["scope_and_limitations"])[:80] or ("Conflict logged" if cl["conflicting_sources"] else "-")
        chk_lines.append(
            f"| `{cl['claim_id']}` | {len(cl['sub_claims'])} | **`{cl['verdict']}`** | `{e0.get('source_id', '-')}` {e0.get('location', '')} | `{e0.get('match_level', '-')}` | {str(e0.get('quote', '-'))[:90].replace('|', '/')} | {lim.replace('|', '/')} |"
        )
    write_text_lf(output_dir / "evidence-audit-checklist.md", "\n".join(chk_lines))

    # Build contract-adapted result.json
    artifacts = [
        "result.json",
        "verification-report.md",
        "evidence-audit-checklist.md",
        "evidence-cards.csv",
        "subclaims-audit.csv",
        "conflicts-and-limits.md",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [
        {"source_id": it["file"], "sha256": it["sha256"], "bytes": it["bytes"]}
        for it in (m_index.get("inventory") or [])
        if it.get("role") == "source_material"
    ]
    uncertainties = spec.get("uncertainties") or {
        "source_gap": [],
        "conflicting_evidence": [c["claim_id"] for c in conflict_records],
        "human_confirmation_needed": [],
        "runtime_blocked": list(m_index.get("runtime_alerts") or []),
    }
    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "summary": exec_sum,
        "verdict_counts": dict(verdict_counts),
        "claims": normalized_claims,
        "conflicts": conflict_records,
        "limitations": limit_records,
        "sources": sources_list,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "artifacts": artifacts,
        "change_log": list(spec.get("change_log") or []),
        "result": {
            "answer_markdown": (answer_md.strip() or exec_sum),
            "verdict_counts": dict(verdict_counts),
            "claims": normalized_claims,
            "artifacts": artifacts,
            "change_log": list(spec.get("change_log") or []),
        },
    }
    adapted = adapt_result_to_contract(raw_result, case_obj)
    clear_checkpoint_marker(work_dir)
    result_path = output_dir / "result.json"
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    validation_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": adapted.get("case_id"),
        "status": adapted.get("status"),
        "valid": len(errors) == 0,
        "checks": checks,
        "metrics": {
            **counters,
            "verdict_counts": dict(verdict_counts),
        },
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", validation_obj)

    print(f"=== claim-evidence-verifier build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | claims={counters['claims_total']} | subclaims={counters['subclaims_total']} | valid={validation_obj['valid']}")
    print(f"verdicts={dict(verdict_counts)} | quotes_grounded={counters['quotes_grounded']}/{counters['quotes_total']} | errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    print(f"artifacts: {', '.join(artifacts)}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="verify_engine.py",
        description="Deterministic literature claim verification engine (init -> build).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Parse claims-to-verify.json, index corpus, rank candidate evidence, write partial checkpoint.")
    p_init.add_argument("--case", default="", help="Path to /input/case.json")
    p_init.add_argument("--claims", default="", help="Optional explicit path to claims-to-verify.json")
    p_init.add_argument("--input", required=True, help="Input directory (/input)")
    p_init.add_argument("--work", required=True, help="Working directory (/app/work)")
    p_init.add_argument("--output", required=True, help="Output directory (/app/output)")
    p_init.add_argument("--material", action="append", default=[], help="Optional extra source file path")
    p_init.set_defaults(func=cmd_init)

    p_build = sub.add_parser("build", help="Audit verify-spec.json with 10 deterministic guardrails and render deliverables.")
    p_build.add_argument("--spec", required=True, help="Path to /app/work/verify-spec.json")
    p_build.add_argument("--answer-file", default="", help="Optional reviewer markdown narrative")
    p_build.add_argument("--case", default="", help="Path to /input/case.json")
    p_build.add_argument("--input", required=True, help="Input directory (/input)")
    p_build.add_argument("--index", default="", help="Path to /app/work/material-index.json")
    p_build.add_argument("--work", required=True, help="Working directory (/app/work)")
    p_build.add_argument("--output", required=True, help="Output directory (/app/output)")
    p_build.add_argument("--strict", action="store_true", help="Exit non-zero if any error or warning occurs")
    p_build.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
