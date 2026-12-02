#!/usr/bin/env python3
"""Extract page-aware text, reading order, tables, and conservative sentence units from a PDF or text file."""

import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

VERSION = "2.0.0"
KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "related work", "preliminaries",
    "methods", "method", "methodology", "materials and methods", "experimental",
    "experimental section", "experimental setup", "experiments", "evaluation",
    "results", "discussion", "results and discussion", "ablation study",
    "limitations", "ethics statement", "broader impact", "conclusion",
    "conclusions", "summary", "acknowledgements", "acknowledgments", "keywords",
    "references", "bibliography", "appendix", "supplementary information",
    "supplementary material", "data availability", "author contributions",
    "conflict of interest", "conflicts of interest", "funding",
}
CAPTION_RE = re.compile(r"^(?:fig(?:ure)?s?|table|scheme|algorithm)\s*\.?\s*(?:[S]?\d+|[IVX]+)\b", re.I)
TABLE_CAPTION_RE = re.compile(r"^table\s*\.?\s*(?:[S]?\d+|[IVX]+)\b", re.I)
MARKDOWN_HEADING_RE = re.compile(r"^#{1,6}\s+\S+")
ROMAN_HEADING_RE = re.compile(r"^[IVX]+\.\s+[A-Z][^\n]{0,120}$")
NUMBERED_HEADING_RE = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{0,150}$")
APPENDIX_HEADING_RE = re.compile(r"^(?:appendix|supplementary(?:\s+(?:material|information|note|table|figure))?)\s+[A-Z0-9]+(?:[.:]\s*\S.*)?$", re.I)
REFERENCE_START_RE = re.compile(r"^(?:\[\d+\]|\d+\.\s+)\S+")
PAGE_NUMBER_RE = re.compile(r"^(?:\d+|[ivxlcdm]+|page\s+\d+(?:\s+of\s+\d+)?)$", re.I)
TERMINAL_RE = re.compile(r"[.!?][\"'”’)\]]*$")
METADATA_LINE_RE = re.compile(
    r"^(?:arxiv:|doi:|10\.\d{4,9}/|issn\b|eissn\b|received\b|accepted\b|published\b|preprint\b|"
    r"research\s+article\b|original\s+article\b|review\s+article\b|copyright\b|©|https?://)",
    re.I,
)
ABBREVIATIONS = {
    "al", "approx", "ca", "cf", "ch", "dept", "dr", "e.g", "eq", "eqs", "et", "etc",
    "fig", "figs", "i.e", "inc", "ltd", "mol", "mr", "mrs", "ms", "no", "nos",
    "pp", "prof", "ref", "refs", "sec", "secs", "sp", "spp", "st", "suppl",
    "tab", "tabs", "univ", "var", "vol", "vs", "wt",
}
MATH_OR_URL_MASK_RE = re.compile(
    r"\$\$.*?\$\$|(?<!\$)\$[^$\n]+?\$(?!\$)|\\\(.*?\\\)|\\\[.*?\\\]|https?://[^\s<>]+",
    re.S | re.I,
)
ACRONYM_LONG_SHORT_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9\-/ ]{3,70}?)\s*\(([A-Z][A-Za-z0-9\-]{1,11})\)")
ACRONYM_SHORT_LONG_RE = re.compile(r"\b([A-Z][A-Za-z0-9\-]{1,11})\s*\(([A-Za-z][A-Za-z0-9\-/ ]{4,70}?)\)")
PHRASE_CANDIDATE_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+|[A-Za-z]{3,}(?:\s+[A-Za-z]{3,}){1,2})\b")
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "using", "based",
    "between", "during", "after", "before", "under", "over", "above", "below",
    "such", "these", "those", "their", "there", "where", "which", "while", "when",
    "were", "was", "are", "have", "has", "had", "been", "being", "can", "could",
    "may", "might", "should", "would", "will", "also", "both", "each", "more",
    "most", "than", "only", "very", "well", "here", "shown", "table", "figure",
    "section", "results", "discussion", "introduction", "conclusion", "conclusions",
    "methods", "abstract", "paper", "study", "work", "method", "approach", "however",
    "therefore", "thus", "furthermore", "moreover", "although", "because", "since",
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Actual PDF, UTF-8 text, or Markdown file")
    parser.add_argument("--out", required=True, help="Output directory for pages.json, units.jsonl, manifest.json")
    parser.add_argument("--first-page", type=int, help="First physical PDF page, 1-based")
    parser.add_argument("--last-page", type=int, help="Last physical PDF page, 1-based")
    parser.add_argument("--layout", action="store_true", help="Use pdftotext -layout or coordinate-sorted PyMuPDF fallback")
    parser.add_argument("--backend", choices=("auto", "pymupdf", "pdftotext"), default="auto", help="Preferred PDF text extraction backend")
    parser.add_argument("--ocr", choices=("auto", "never"), default="auto", help="Attempt local Tesseract OCR on image-only/low-text PDF pages")
    parser.add_argument("--id-prefix", help="Optional unit ID prefix, for example SUP")
    parser.add_argument("--min-chars", type=int, default=20, help="Warn below this many non-whitespace characters per page")
    return parser.parse_args()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8", newline="\n")


def compact(text):
    return re.sub(r"\s+", " ", text).strip()


def nonempty_lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def repeated_page_furniture(pages):
    occurrences = defaultdict(set)
    for page in pages:
        lines = nonempty_lines(page["text"])
        positions = set(range(min(3, len(lines)))) | set(range(max(0, len(lines) - 3), len(lines)))
        for index in positions:
            key = compact(lines[index])
            if key and len(key) <= 160:
                occurrences[key].add(page["page"])
    return {key for key, page_numbers in occurrences.items() if len(page_numbers) >= 2}


def strip_heading_prefix(value):
    cleaned = value.strip()
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned)
    cleaned = re.sub(r"^(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s*", "", cleaned)
    return cleaned.strip().lower().rstrip(":")


def looks_structural(line):
    value = line.strip()
    plain = strip_heading_prefix(value)
    return bool(
        CAPTION_RE.match(value)
        or MARKDOWN_HEADING_RE.match(value)
        or NUMBERED_HEADING_RE.match(value)
        or ROMAN_HEADING_RE.match(value)
        or APPENDIX_HEADING_RE.match(value)
        or REFERENCE_START_RE.match(value)
        or plain in KNOWN_HEADINGS
    )


def page_blocks(text):
    """Split on blank lines and conservative structural starts without dropping any nonblank line."""
    blocks, current = [], []

    def flush():
        if current:
            blocks.append(list(current))
            current.clear()

    for line in text.splitlines():
        if not line.strip():
            flush()
            continue
        if current and looks_structural(line):
            flush()
        elif current and len(current) == 1 and looks_structural(current[0]) and not CAPTION_RE.match(current[0]):
            flush()
        current.append(line.rstrip())
    flush()
    return blocks


def looks_like_space_table(lines):
    if len(lines) < 3:
        return False
    multi_gap_lines = sum(1 for line in lines if len(re.findall(r"\S+\s{3,}\S+", line)) >= 2)
    avg_len = sum(len(line) for line in lines) / len(lines)
    return multi_gap_lines >= max(2, int(0.6 * len(lines) + 0.5)) and avg_len <= 120


def looks_like_pipe_table(lines):
    pipe_lines = [line for line in lines if "|" in line and len(line.split("|")) >= 3]
    return len(pipe_lines) >= 2


def preliminary_kind(lines, repeated, kind_hint=None):
    if kind_hint == "table":
        return "table"
    values = [line.strip() for line in lines if line.strip()]
    joined = compact(" ".join(values))
    if joined and all(compact(value) in repeated for value in values):
        return "running_header"
    if PAGE_NUMBER_RE.match(joined):
        return "page_footer"
    if CAPTION_RE.match(joined):
        return "caption"
    plain = strip_heading_prefix(joined)
    if (
        MARKDOWN_HEADING_RE.match(joined)
        or plain in KNOWN_HEADINGS
        or NUMBERED_HEADING_RE.match(joined)
        or ROMAN_HEADING_RE.match(joined)
        or APPENDIX_HEADING_RE.match(joined)
    ):
        return "heading"
    raw = "\n".join(lines)
    if "$$" in raw or "\\[" in raw or re.match(r"^\s*\\begin\{(?:equation|align|gather|multline)\*?\}", raw):
        return "formula"
    tsv_lines = [line for line in values if "\t" in line]
    if looks_like_pipe_table(values) or len(tsv_lines) >= 2 or looks_like_space_table(values):
        return "table"
    if REFERENCE_START_RE.match(joined):
        return "reference"
    return "body"


def normalize_block(lines, kind):
    raw = "\n".join(lines).strip()
    normalization = []
    if kind in {"running_header", "page_footer", "table", "formula"}:
        text = raw
    else:
        dehyphenated, count = re.subn(
            r"([A-Za-z]{2})[-\u00ad]\s*\n\s*([a-z]{2})",
            lambda match: match.group(1) + match.group(2),
            raw,
        )
        if count:
            normalization.append(f"joined_line_end_hyphens:{count}")
        text = compact(dehyphenated)
        if text != raw:
            normalization.append("collapsed_layout_whitespace")
    return text, normalization


def _try_merge_pair(blocks, left, right, removed, warnings, reason_tag, page_pair):
    left_text, right_text = blocks[left]["source"], blocks[right]["source"]
    terminal = bool(TERMINAL_RE.search(left_text))
    strong = (
        bool(re.search(r"[,;:—–-]$", left_text))
        or (not terminal and bool(re.match(r"^[a-z0-9([{\"']", right_text)))
    )
    if strong:
        blocks[left]["source"] = compact(left_text + " " + right_text)
        blocks[left]["pages"] = sorted(set(blocks[left]["pages"] + blocks[right]["pages"]))
        if "column" in blocks[right]:
            blocks[left]["column"] = blocks[right]["column"]
        blocks[left]["normalization"].append(reason_tag)
        removed.add(right)
        if re.search(r"[A-Za-z]{2}[-\u00ad]$", left_text) and re.match(r"^[a-z]{2}", right_text):
            warnings.append({
                "type": "cross_page_hyphen_requires_review",
                "pages": page_pair,
                "left_source_tail": left_text[-80:],
                "right_source_head": right_text[:80],
                "reason": "Distinguish a split word from a meaningful compound hyphen using the original pages; do not silently delete it.",
            })
        return True
    if not terminal:
        warnings.append({
            "type": "possible_cross_page_continuation",
            "left_source_tail": left_text[-100:],
            "right_source_head": right_text[:100],
            "pages": page_pair,
        })
    return False


def merge_cross_column_within_page(blocks):
    warnings = []
    removed = set()
    by_page = defaultdict(list)
    for index, block in enumerate(blocks):
        by_page[block["pages"][0]].append(index)
    for page_num in sorted(by_page):
        indices = by_page[page_num]
        col1 = [i for i in indices if i not in removed and blocks[i].get("column") == 1 and blocks[i]["kind"] == "body"]
        col2 = [i for i in indices if i not in removed and blocks[i].get("column") == 2 and blocks[i]["kind"] == "body"]
        if not col1 or not col2:
            continue
        left, right = col1[-1], col2[0]
        if left >= right:
            continue
        intervening = [
            blocks[i] for i in range(left + 1, right)
            if i not in removed and blocks[i]["kind"] not in {"running_header", "page_footer"}
        ]
        if not intervening:
            _try_merge_pair(blocks, left, right, removed, warnings, "merged_cross_column", [page_num, page_num])
    return [block for index, block in enumerate(blocks) if index not in removed], warnings


def merge_cross_page(blocks):
    """Merge strong continuations across columns and contiguous pages; retain ambiguous boundaries as warnings."""
    blocks = [dict(block, pages=list(block["pages"]), normalization=list(block.get("normalization") or [])) for block in blocks]
    blocks, col_warnings = merge_cross_column_within_page(blocks)
    warnings = list(col_warnings)
    by_page = defaultdict(list)
    for index, block in enumerate(blocks):
        by_page[block["pages"][0]].append(index)
    page_numbers = sorted(by_page)
    removed = set()
    for left_page, right_page in zip(page_numbers, page_numbers[1:]):
        if right_page != left_page + 1:
            warnings.append({
                "type": "noncontiguous_pages_not_merged",
                "pages": [left_page, right_page],
                "reason": "an empty or unreadable intervening page requires inspection",
            })
            continue
        left_indices = [
            i for i, block in enumerate(blocks)
            if i not in removed and block["kind"] == "body" and block["pages"][-1] == left_page
        ]
        right_indices = [
            i for i in by_page[right_page]
            if i not in removed and blocks[i]["kind"] == "body"
        ]
        if not left_indices or not right_indices:
            continue
        left, right = left_indices[-1], right_indices[0]
        intervening = [
            blocks[i] for i in range(left + 1, right)
            if i not in removed and blocks[i]["kind"] not in {"running_header", "page_footer"}
        ]
        if intervening:
            continue
        _try_merge_pair(blocks, left, right, removed, warnings, "merged_cross_page", [left_page, right_page])
    return [block for index, block in enumerate(blocks) if index not in removed], warnings


def _mask_spans_for_sentence_split(text):
    chars = list(text)
    for match in MATH_OR_URL_MASK_RE.finditer(text):
        for idx in range(match.start(), match.end()):
            chars[idx] = "X"
    return "".join(chars)


def split_sentences(text):
    """Conservative math-safe boundary detection; concatenation with single spaces reproduces compact(text)."""
    if not text:
        return []
    masked = _mask_spans_for_sentence_split(text)
    boundaries = list(re.finditer(r"([.!?][\"'”’)\]]*)\s+", masked))
    sentences, start = [], 0
    for match in boundaries:
        token = match.group(1)
        punctuation = token[0]
        prefix = masked[:match.start(1) + 1]
        remainder = masked[match.end():]
        next_visible = remainder.lstrip("([{\"'“‘")
        if punctuation == ".":
            last_word = re.search(r"([A-Za-z]+(?:\.[A-Za-z]+)*)\.$", prefix)
            if last_word and last_word.group(1).lower() in ABBREVIATIONS:
                continue
            if re.search(r"\b[A-Z]\.$", prefix):
                continue
            if re.search(r"^\s*\d+\.$", prefix):
                continue
        if punctuation == "." and next_visible and next_visible[0].islower():
            continue
        end = match.start(1) + len(token)
        sentence = text[start:end].strip()
        if sentence:
            sentences.append(sentence)
        start = match.end()
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    if not sentences:
        sentences = [text]
    if " ".join(sentences) != compact(text):
        raise ValueError("Sentence segmentation failed source-coverage assertion")
    return sentences


def _is_metadata_block(source):
    stripped = source.strip()
    if not stripped:
        return True
    first_line = stripped.splitlines()[0].strip()
    return bool(METADATA_LINE_RE.match(first_line))


def _choose_title_block_index(blocks):
    page1_candidates = [
        (i, block) for i, block in enumerate(blocks)
        if block["pages"][0] == 1
        and block["kind"] in {"body", "heading"}
        and len(block["source"]) <= 500
        and not _is_metadata_block(block["source"])
    ]
    if not page1_candidates:
        return None
    # Prefer Markdown H1 if present on page 1
    for i, block in page1_candidates:
        if re.match(r"^#\s+\S+", block["source"]):
            return i
    # If font size metadata exists on page 1, pick largest font in upper portion
    with_font = [(i, block) for i, block in page1_candidates if block.get("max_font_size")]
    if with_font:
        sizes = sorted(block["max_font_size"] for _, block in with_font)
        median_size = sizes[len(sizes) // 2]
        top_candidates = [
            (i, block) for i, block in with_font[:6]
            if block["max_font_size"] >= median_size * 1.12
        ]
        if top_candidates:
            return max(top_candidates, key=lambda item: (item[1]["max_font_size"], -item[0]))[0]
    return page1_candidates[0][0]


def build_units(blocks, id_prefix, source_type):
    prefix = ""
    if id_prefix:
        if not re.fullmatch(r"[A-Za-z0-9]+", id_prefix):
            raise ValueError("--id-prefix must contain only ASCII letters and digits")
        prefix = id_prefix.upper() + "-"
    title_index = _choose_title_block_index(blocks)
    units = []
    section = "Unknown"
    in_references = False
    paragraph_number = 0
    for block_idx, block in enumerate(blocks):
        source = block["source"]
        if not source:
            continue
        kind = block["kind"]
        if block_idx == title_index:
            kind = "title"
        elif kind == "heading":
            cleaned = re.sub(r"^#{1,6}\s+", "", compact(source))
            section = re.sub(r"^(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s*", "", cleaned).rstrip(":") or cleaned
            in_references = section.strip().lower() in {"references", "bibliography"}
        elif in_references and kind in {"body", "reference"}:
            kind = "reference"
        paragraph_number += 1
        paragraph_id = f"{prefix}P{paragraph_number:04d}"
        pieces = split_sentences(source) if kind in {"body", "caption"} else [source]
        for sentence_index, sentence in enumerate(pieces, 1):
            row = {
                "unit_id": f"{paragraph_id}-S{sentence_index:02d}",
                "paragraph_id": paragraph_id,
                "sentence_index": sentence_index,
                "pages": block["pages"],
                "source_type": source_type,
                "section": section,
                "kind": kind,
                "source": sentence,
                "normalization": block["normalization"],
                "status": "pending",
                "target": "",
                "term_ids": [],
                "translation_note": "",
                "relation_checked": False,
                "uncertainty": "",
                "exclusion_reason": "",
            }
            if block.get("bbox"):
                row["bbox"] = block["bbox"]
            units.append(row)
    return units


def _rect_contains_center(outer, inner, tol=2.0):
    cx = (inner[0] + inner[2]) / 2.0
    cy = (inner[1] + inner[3]) / 2.0
    return (outer[0] - tol) <= cx <= (outer[2] + tol) and (outer[1] - tol) <= cy <= (outer[3] + tol)


def _order_band_blocks(band_items, page_width):
    if len(band_items) <= 1:
        return [dict(item, column=0) for item in band_items]
    mid = page_width * 0.50
    left = [item for item in band_items if (item["bbox"][0] + item["bbox"][2]) / 2.0 < mid and item["bbox"][2] <= page_width * 0.56]
    right = [item for item in band_items if (item["bbox"][0] + item["bbox"][2]) / 2.0 >= mid and item["bbox"][0] >= page_width * 0.44]
    other = [item for item in band_items if item not in left and item not in right]
    if left and right and not other:
        left_sorted = sorted(left, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))
        right_sorted = sorted(right, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))
        return [dict(b, column=1) for b in left_sorted] + [dict(b, column=2) for b in right_sorted]
    return [dict(b, column=0) for b in sorted(band_items, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))]


def order_page_blocks(items, page_width):
    """Order page items with spanning-block XY-cut bands and left-then-right column flow."""
    if not items:
        return []
    mid = page_width * 0.50
    has_left = any((b["bbox"][0] + b["bbox"][2]) / 2.0 < mid and b["bbox"][2] <= page_width * 0.56 for b in items)
    has_right = any((b["bbox"][0] + b["bbox"][2]) / 2.0 >= mid and b["bbox"][0] >= page_width * 0.44 for b in items)
    if not (has_left and has_right):
        return [dict(b, column=0) for b in sorted(items, key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))]

    spanning, columnar = [], []
    for item in items:
        x0, _, x1, _ = item["bbox"]
        width = x1 - x0
        if width > page_width * 0.58 or (x0 < page_width * 0.44 and x1 > page_width * 0.56):
            spanning.append(item)
        else:
            columnar.append(item)

    spanning.sort(key=lambda b: (round(b["bbox"][1], 1), round(b["bbox"][0], 1)))
    ordered = []
    prev_y = float("-inf")
    for span_item in spanning:
        band = [b for b in columnar if prev_y <= (b["bbox"][1] + b["bbox"][3]) / 2.0 < span_item["bbox"][1]]
        ordered.extend(_order_band_blocks(band, page_width))
        ordered.append(dict(span_item, column=0))
        prev_y = span_item["bbox"][1]
    tail = [b for b in columnar if (b["bbox"][1] + b["bbox"][3]) / 2.0 >= prev_y]
    ordered.extend(_order_band_blocks(tail, page_width))
    return ordered


def _serialize_table_rows(rows):
    cleaned_rows = []
    for row in rows:
        cells = [compact(str(c or "")).replace("|", "\\|") for c in row]
        if any(cells):
            cleaned_rows.append(cells)
    if len(cleaned_rows) < 2:
        return ""
    col_count = max(len(r) for r in cleaned_rows)
    if col_count < 2:
        return ""
    lines = []
    for idx, r in enumerate(cleaned_rows):
        padded = r + [""] * (col_count - len(r))
        lines.append("| " + " | ".join(padded) + " |")
        if idx == 0:
            lines.append("| " + " | ".join(["---"] * col_count) + " |")
    return "\n".join(lines)


def _split_block_lines_with_meta(lines, bbox, max_font_size, is_bold, kind_hint=None, normalization=None):
    sub_blocks = page_blocks("\n".join(lines))
    if not sub_blocks:
        return []
    return [{
        "lines": sb,
        "bbox": bbox,
        "max_font_size": max_font_size,
        "is_bold": is_bold,
        "kind_hint": kind_hint,
        "normalization": list(normalization or []),
    } for sb in sub_blocks]


def _run_tesseract_on_png(png_path):
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return ""
    completed = subprocess.run(
        [tesseract, str(png_path), "stdout", "-l", "eng"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()


def _extract_pdf_pymupdf(source, raw_path, args):
    with contextlib.redirect_stdout(sys.stderr):
        try:
            import pymupdf as _pdf_mod  # type: ignore
        except ImportError:
            import fitz as _pdf_mod  # type: ignore

    doc = _pdf_mod.open(str(source))
    page_records = []
    extra_warnings = []
    ocr_candidate_pages = []
    ocr_attempted_pages = []
    ocr_succeeded_pages = []
    visual_inspection_pages = []

    try:
        if getattr(doc, "needs_pass", False):
            raise RuntimeError("PDF is encrypted and requires a password")
        total = int(doc.page_count)
        start = max(1, args.first_page or 1)
        if start > total:
            raise RuntimeError("requested PDF page range exceeds document page count")
        end = min(total, args.last_page or total)
        if args.last_page and args.last_page > total:
            extra_warnings.append({
                "type": "requested_page_range_truncated",
                "requested_last_page": args.last_page,
                "actual_page_count": total,
            })

        for page_num in range(start, end + 1):
            page = doc.load_page(page_num - 1)
            rect = page.rect
            page_width = float(rect.width or 595.0)
            page_height = float(rect.height or 842.0)

            table_items = []
            table_bboxes = []
            if hasattr(page, "find_tables"):
                try:
                    with contextlib.redirect_stdout(sys.stderr):
                        found = page.find_tables()
                    for tbl in getattr(found, "tables", []) or []:
                        rows = tbl.extract()
                        md_table = _serialize_table_rows(rows)
                        if md_table:
                            tbbox = [round(float(v), 2) for v in tbl.bbox]
                            table_bboxes.append(tbbox)
                            table_items.append({
                                "lines": md_table.splitlines(),
                                "bbox": tbbox,
                                "max_font_size": 0.0,
                                "is_bold": False,
                                "kind_hint": "table",
                                "normalization": ["pymupdf_find_tables"],
                            })
                except Exception:
                    pass

            with contextlib.redirect_stdout(sys.stderr):
                page_dict = page.get_text("dict")

            image_bboxes = []
            raw_text_items = []
            for blk in page_dict.get("blocks", []):
                btype = blk.get("type")
                bbox = [round(float(v), 2) for v in blk.get("bbox", (0, 0, 0, 0))]
                if btype == 1:
                    image_bboxes.append(bbox)
                    continue
                if btype != 0:
                    continue
                if any(_rect_contains_center(tb, bbox) for tb in table_bboxes):
                    continue
                lines_text = []
                max_font = 0.0
                is_bold = False
                for line in blk.get("lines", []):
                    spans = line.get("spans", [])
                    line_parts = []
                    prev_x1 = None
                    for sp in spans:
                        stext = sp.get("text", "")
                        if not stext:
                            continue
                        sbbox = sp.get("bbox", (0, 0, 0, 0))
                        fsize = float(sp.get("size", 0.0) or 0.0)
                        max_font = max(max_font, fsize)
                        flags = int(sp.get("flags", 0) or 0)
                        fname = str(sp.get("font", "")).lower()
                        if (flags & 16) or "bold" in fname:
                            is_bold = True
                        if prev_x1 is not None and (sbbox[0] - prev_x1) > max(2.0, fsize * 0.25):
                            if line_parts and not line_parts[-1].endswith(" ") and not stext.startswith(" "):
                                line_parts.append(" ")
                        line_parts.append(stext)
                        prev_x1 = sbbox[2]
                    joined_line = "".join(line_parts).rstrip()
                    if joined_line.strip():
                        lines_text.append(joined_line)
                if lines_text:
                    raw_text_items.append({
                        "lines": lines_text,
                        "bbox": bbox,
                        "max_font_size": round(max_font, 2),
                        "is_bold": is_bold,
                        "kind_hint": None,
                        "normalization": [],
                    })

            ordered = order_page_blocks(raw_text_items + table_items, page_width)
            split_items = []
            for item in ordered:
                if item.get("kind_hint") == "table":
                    split_items.append(item)
                else:
                    for sub in _split_block_lines_with_meta(
                        item["lines"], item["bbox"], item["max_font_size"],
                        item["is_bold"], item.get("kind_hint"), item.get("normalization"),
                    ):
                        sub["column"] = item.get("column", 0)
                        split_items.append(sub)

            joined_text = "\n\n".join("\n".join(it["lines"]) for it in split_items)
            char_count = len(re.sub(r"\s+", "", joined_text))

            if args.ocr == "auto" and char_count < args.min_chars and (image_bboxes or char_count == 0):
                ocr_candidate_pages.append(page_num)
                if shutil.which("tesseract"):
                    ocr_attempted_pages.append(page_num)
                    with tempfile.TemporaryDirectory() as tmpdir:
                        png_path = Path(tmpdir) / f"page_{page_num}.png"
                        page.get_pixmap(dpi=200).save(str(png_path))
                        ocr_text = _run_tesseract_on_png(png_path)
                    if ocr_text and len(re.sub(r"\s+", "", ocr_text)) >= args.min_chars:
                        ocr_succeeded_pages.append(page_num)
                        split_items = [
                            {
                                "lines": sb,
                                "bbox": [0.0, 0.0, round(page_width, 2), round(page_height, 2)],
                                "max_font_size": 0.0,
                                "is_bold": False,
                                "kind_hint": None,
                                "column": 0,
                                "normalization": ["ocr_extracted"],
                            }
                            for sb in page_blocks(ocr_text)
                        ]
                        joined_text = "\n\n".join("\n".join(it["lines"]) for it in split_items)
                        char_count = len(re.sub(r"\s+", "", joined_text))
                else:
                    visual_inspection_pages.append(page_num)
            elif image_bboxes and char_count < args.min_chars:
                visual_inspection_pages.append(page_num)

            page_records.append({
                "page": page_num,
                "width": round(page_width, 2),
                "height": round(page_height, 2),
                "text": joined_text,
                "char_count": char_count,
                "image_count": len(image_bboxes),
                "table_count": len(table_items),
                "items": split_items,
            })
    finally:
        doc.close()

    raw_text = "\f".join(rec["text"] for rec in page_records) + ("\f" if page_records else "")
    raw_path.write_text(raw_text, encoding="utf-8", newline="\n")
    return {
        "parser": "pymupdf_structured",
        "parser_warning": "",
        "first_page": start,
        "page_records": page_records,
        "extra_warnings": extra_warnings,
        "ocr_candidate_pages": sorted(set(ocr_candidate_pages)),
        "ocr_attempted_pages": sorted(set(ocr_attempted_pages)),
        "ocr_succeeded_pages": sorted(set(ocr_succeeded_pages)),
        "visual_inspection_pages": sorted(set(visual_inspection_pages)),
    }


def _extract_pdf_pdftotext_bbox(source, raw_path, args):
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("pdftotext is unavailable")
    command = [executable, "-bbox-layout"]
    if args.first_page is not None:
        command.extend(["-f", str(args.first_page)])
    if args.last_page is not None:
        command.extend(["-l", str(args.last_page)])
    command.extend([str(source), "-"])
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=120)
    if completed.returncode != 0 or "<page" not in completed.stdout:
        raise RuntimeError(f"pdftotext -bbox-layout failed: {completed.stderr.strip()}")
    root = ET.fromstring(completed.stdout)
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}", 1)[0] + "}"
    page_records = []
    start_page = args.first_page or 1
    for idx, page_el in enumerate(root.iter(f"{ns}page")):
        page_num = start_page + idx
        page_width = float(page_el.attrib.get("width", "595"))
        page_height = float(page_el.attrib.get("height", "842"))
        raw_items = []
        for block_el in page_el.iter(f"{ns}block"):
            bbox = [
                round(float(block_el.attrib.get("xMin", "0")), 2),
                round(float(block_el.attrib.get("yMin", "0")), 2),
                round(float(block_el.attrib.get("xMax", "0")), 2),
                round(float(block_el.attrib.get("yMax", "0")), 2),
            ]
            lines = []
            for line_el in block_el.iter(f"{ns}line"):
                words = [w.text.strip() for w in line_el.iter(f"{ns}word") if w.text and w.text.strip()]
                if words:
                    lines.append(" ".join(words))
            if lines:
                raw_items.append({
                    "lines": lines, "bbox": bbox, "max_font_size": 0.0,
                    "is_bold": False, "kind_hint": None, "normalization": [],
                })
        ordered = order_page_blocks(raw_items, page_width)
        split_items = []
        for item in ordered:
            for sub in _split_block_lines_with_meta(item["lines"], item["bbox"], 0.0, False, None, []):
                sub["column"] = item.get("column", 0)
                split_items.append(sub)
        joined_text = "\n\n".join("\n".join(it["lines"]) for it in split_items)
        page_records.append({
            "page": page_num,
            "width": round(page_width, 2),
            "height": round(page_height, 2),
            "text": joined_text,
            "char_count": len(re.sub(r"\s+", "", joined_text)),
            "image_count": 0,
            "table_count": 0,
            "items": split_items,
        })
    raw_text = "\f".join(rec["text"] for rec in page_records) + ("\f" if page_records else "")
    raw_path.write_text(raw_text, encoding="utf-8", newline="\n")
    return {
        "parser": "pdftotext_bbox",
        "parser_warning": completed.stderr.strip(),
        "first_page": start_page,
        "page_records": page_records,
        "extra_warnings": [],
        "ocr_candidate_pages": [],
        "ocr_attempted_pages": [],
        "ocr_succeeded_pages": [],
        "visual_inspection_pages": [],
    }


def _extract_pdf_pdftotext_plain(source, raw_path, args):
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("pdftotext is unavailable")
    command = [executable, "-enc", "UTF-8"]
    if args.layout:
        command.append("-layout")
    if args.first_page is not None:
        command.extend(["-f", str(args.first_page)])
    if args.last_page is not None:
        command.extend(["-l", str(args.last_page)])
    command.extend([str(source), str(raw_path)])
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=120)
    if completed.returncode != 0:
        raise RuntimeError(f"pdftotext failed with exit {completed.returncode}: {completed.stderr.strip()}")
    text = raw_path.read_text(encoding="utf-8-sig")
    page_texts = text.replace("\r\n", "\n").replace("\r", "\n").split("\f")
    if len(page_texts) > 1 and not page_texts[-1].strip():
        page_texts.pop()
    first_page = args.first_page or 1
    page_records = []
    for offset, page_text in enumerate(page_texts):
        items = [{"lines": sb, "bbox": None, "max_font_size": 0.0, "is_bold": False, "kind_hint": None, "column": 0, "normalization": []} for sb in page_blocks(page_text)]
        page_records.append({
            "page": first_page + offset,
            "text": page_text,
            "char_count": len(re.sub(r"\s+", "", page_text)),
            "image_count": 0,
            "table_count": 0,
            "items": items,
        })
    return {
        "parser": "pdftotext",
        "parser_warning": completed.stderr.strip(),
        "first_page": first_page,
        "page_records": page_records,
        "extra_warnings": [],
        "ocr_candidate_pages": [],
        "ocr_attempted_pages": [],
        "ocr_succeeded_pages": [],
        "visual_inspection_pages": [],
    }


def extract_pdf_structured(source, raw_path, args):
    backend = getattr(args, "backend", "auto")
    if backend == "pymupdf":
        return _extract_pdf_pymupdf(source, raw_path, args)
    if backend == "pdftotext":
        if not args.layout:
            try:
                return _extract_pdf_pdftotext_bbox(source, raw_path, args)
            except Exception:
                pass
        return _extract_pdf_pdftotext_plain(source, raw_path, args)

    # auto mode: prefer PyMuPDF coordinate parser unless unavailable, then pdftotext-bbox, then pdftotext
    pymupdf_error = None
    try:
        return _extract_pdf_pymupdf(source, raw_path, args)
    except ImportError:
        pymupdf_error = "PyMuPDF not installed"
    except RuntimeError as exc:
        if "encrypted" in str(exc).lower() or "range" in str(exc).lower():
            raise
        pymupdf_error = str(exc)

    if shutil.which("pdftotext"):
        if not args.layout:
            try:
                return _extract_pdf_pdftotext_bbox(source, raw_path, args)
            except Exception:
                pass
        return _extract_pdf_pdftotext_plain(source, raw_path, args)
    raise RuntimeError(f"Neither PyMuPDF ({pymupdf_error}) nor pdftotext is available; use runtime PDF/OCR tools and record this failure.")


def extract_pdf(source, raw_path, args):
    """Backward-compatible wrapper returning (raw_text, parser_warning, parser_name)."""
    if not hasattr(args, "backend"):
        args.backend = "auto"
    if not hasattr(args, "ocr"):
        args.ocr = "never"
    if not hasattr(args, "min_chars"):
        args.min_chars = 20
    info = extract_pdf_structured(source, raw_path, args)
    return raw_path.read_text(encoding="utf-8-sig"), info["parser_warning"], info["parser"]


def extract_candidate_terms(units):
    acronyms = {}
    phrase_zones = defaultdict(set)
    phrase_counts = Counter()
    phrase_examples = {}

    for unit in units:
        kind = unit.get("kind", "body")
        if kind in {"running_header", "page_footer", "reference", "formula"}:
            continue
        section_lower = str(unit.get("section") or "").lower()
        if "abstract" in section_lower:
            zone = "abstract"
        elif "conclusion" in section_lower or "summary" in section_lower:
            zone = "conclusion"
        elif kind in {"title", "heading", "caption", "table"}:
            zone = kind
        else:
            zone = "body"
        text = unit.get("source", "")
        pages = unit.get("pages", [])
        uid = unit.get("unit_id", "")

        for m in ACRONYM_LONG_SHORT_RE.finditer(text):
            long_form = compact(m.group(1)).strip(" ,;:-")
            short_form = m.group(2).strip()
            if len(long_form.split()) >= 2 and not long_form.lower().startswith(("see ", "fig ", "table ", "eq ")):
                key = short_form
                entry = acronyms.setdefault(key, {
                    "acronym": short_form, "expansion": long_form,
                    "first_unit_id": uid, "pages": set(), "count": 0,
                })
                entry["pages"].update(pages)
                entry["count"] += 1

        for m in ACRONYM_SHORT_LONG_RE.finditer(text):
            short_form = m.group(1).strip()
            long_form = compact(m.group(2)).strip(" ,;:-")
            if len(long_form.split()) >= 2 and not long_form.lower().startswith(("e.g.", "i.e.", "see ")):
                key = short_form
                entry = acronyms.setdefault(key, {
                    "acronym": short_form, "expansion": long_form,
                    "first_unit_id": uid, "pages": set(), "count": 0,
                })
                entry["pages"].update(pages)
                entry["count"] += 1

        words_in_unit = re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", text)
        for n in (2, 3):
            for idx in range(len(words_in_unit) - n + 1):
                gram = words_in_unit[idx:idx + n]
                lower_gram = [w.lower() for w in gram]
                if lower_gram[0] in STOPWORDS or lower_gram[-1] in STOPWORDS:
                    continue
                if all(w in STOPWORDS or len(w) < 3 or w.isdigit() for w in lower_gram):
                    continue
                phrase = " ".join(gram)
                if len(phrase) < 6:
                    continue
                norm_key = phrase.lower()
                phrase_zones[norm_key].add(zone)
                phrase_counts[norm_key] += 1
                phrase_examples.setdefault(norm_key, phrase)
        for m in PHRASE_CANDIDATE_RE.finditer(text):
            phrase = compact(m.group(1))
            if "-" not in phrase:
                continue
            words = phrase.lower().split()
            if all(w in STOPWORDS for w in words) or len(phrase) < 5:
                continue
            norm_key = phrase.lower()
            phrase_zones[norm_key].add(zone)
            phrase_counts[norm_key] += 1
            phrase_examples.setdefault(norm_key, phrase)

    acronym_list = []
    for entry in sorted(acronyms.values(), key=lambda x: (-x["count"], x["acronym"])):
        acronym_list.append({
            "acronym": entry["acronym"],
            "expansion": entry["expansion"],
            "first_unit_id": entry["first_unit_id"],
            "pages": sorted(entry["pages"]),
            "count": entry["count"],
        })

    cross_section_terms = []
    for norm_key, zones in phrase_zones.items():
        count = phrase_counts[norm_key]
        if len(zones) >= 2 or count >= 3:
            cross_section_terms.append({
                "term": phrase_examples[norm_key],
                "zones": sorted(zones),
                "zone_count": len(zones),
                "count": count,
            })
    cross_section_terms.sort(key=lambda x: (-x["zone_count"], -x["count"], x["term"].lower()))
    return {
        "tool": "prepare_source.py",
        "version": VERSION,
        "acronyms": acronym_list[:50],
        "cross_section_terms": cross_section_terms[:80],
    }


def main():
    args = parse_args()
    source = Path(args.source).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    generated = [out / name for name in ("extracted.txt", "pages.json", "units.jsonl", "manifest.json", "candidate_terms.json")]
    if source in generated or any(path.exists() for path in generated):
        print("ERROR: use a fresh output directory; refusing to overwrite source or prior extraction artifacts", file=sys.stderr)
        return 3
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"ERROR: cannot create output directory {out}: {exc}", file=sys.stderr)
        return 3

    def fail(code, message, handoff):
        report = {
            "tool": "prepare_source.py",
            "version": VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "source_name": source.name,
            "checked_path": str(source),
            "status": "failed",
            "exit_code": code,
            "error": message,
            "handoff": handoff,
        }
        try:
            write_json(out / "manifest.json", report)
        except OSError as exc:
            print(f"ERROR: could not persist failure manifest: {exc}", file=sys.stderr)
        print(f"ERROR: {message}", file=sys.stderr)
        return code

    if not source.is_file():
        return fail(3, f"source is not a file: {source}", "Provide the actual source file or correct the input path; do not substitute a same-named paper.")
    if args.first_page is not None and args.first_page < 1 or args.last_page is not None and args.last_page < 1:
        return fail(3, "page numbers must be positive", "Correct the page arguments and rerun in a fresh output directory.")
    if args.first_page and args.last_page and args.first_page > args.last_page:
        return fail(3, "--first-page cannot exceed --last-page", "Correct the page range and rerun in a fresh output directory.")
    if source.suffix.lower() != ".pdf" and (args.first_page or args.last_page or args.layout):
        return fail(3, "PDF page/layout options require a PDF source", "Remove PDF-only options or provide the actual PDF.")

    raw_path = out / "extracted.txt"
    try:
        if source.suffix.lower() == ".pdf":
            info = extract_pdf_structured(source, raw_path, args)
            parser = info["parser"]
            parser_warning = info["parser_warning"]
            first_page = info["first_page"]
            source_type = "pdf"
            page_records = info["page_records"]
            extra_warnings = info["extra_warnings"]
            ocr_candidate_pages = info["ocr_candidate_pages"]
            ocr_attempted_pages = info["ocr_attempted_pages"]
            ocr_succeeded_pages = info["ocr_succeeded_pages"]
            visual_inspection_pages = list(info["visual_inspection_pages"])
        else:
            text = source.read_text(encoding="utf-8-sig")
            raw_path.write_text(text, encoding="utf-8", newline="\n")
            parser_warning = ""
            parser = "utf8_text"
            first_page = 1
            source_type = "text"
            page_texts = text.replace("\r\n", "\n").replace("\r", "\n").split("\f")
            if len(page_texts) > 1 and not page_texts[-1].strip():
                page_texts.pop()
            page_records = []
            for offset, page_text in enumerate(page_texts):
                items = [{"lines": sb, "bbox": None, "max_font_size": 0.0, "is_bold": False, "kind_hint": None, "column": 0, "normalization": []} for sb in page_blocks(page_text)]
                page_records.append({
                    "page": first_page + offset,
                    "text": page_text,
                    "char_count": len(re.sub(r"\s+", "", page_text)),
                    "image_count": 0,
                    "table_count": 0,
                    "items": items,
                })
            extra_warnings = []
            ocr_candidate_pages = []
            ocr_attempted_pages = []
            ocr_succeeded_pages = []
            visual_inspection_pages = []
    except (OSError, UnicodeError, RuntimeError, subprocess.TimeoutExpired, ET.ParseError) as exc:
        return fail(3, str(exc), "Inspect the actual input, available PDF/OCR tools and permissions; record any subsequent manual extraction.")

    pages = []
    for rec in page_records:
        char_count = rec["char_count"]
        warning = ""
        if char_count == 0:
            warning = "empty_logical_text_page; inspect source pagination" if source_type == "text" else "no_extracted_text; inspect rendered page or use OCR"
        elif char_count < args.min_chars:
            warning = "low_text_volume; inspect rendered page before assuming empty content"
        pages.append({
            "page": rec["page"],
            "text": rec["text"],
            "char_count": char_count,
            "image_count": rec.get("image_count", 0),
            "table_count": rec.get("table_count", 0),
            "warning": warning,
        })

    repeated = repeated_page_furniture(pages)
    blocks = []
    for rec in page_records:
        has_table_caption = False
        has_structured_table = rec.get("table_count", 0) > 0
        for item in rec["items"]:
            kind = preliminary_kind(item["lines"], repeated, item.get("kind_hint"))
            if kind == "table":
                has_structured_table = True
            if kind == "caption" and TABLE_CAPTION_RE.match(compact(" ".join(item["lines"]))):
                has_table_caption = True
            normalized, norm_flags = normalize_block(item["lines"], kind)
            combined_norm = list(item.get("normalization") or []) + norm_flags
            if normalized:
                blocks.append({
                    "pages": [rec["page"]],
                    "kind": kind,
                    "source": normalized,
                    "normalization": combined_norm,
                    "bbox": item.get("bbox"),
                    "max_font_size": item.get("max_font_size", 0.0),
                    "column": item.get("column", 0),
                })
        if has_table_caption and rec.get("image_count", 0) > 0 and not has_structured_table:
            visual_inspection_pages.append(rec["page"])
            extra_warnings.append({
                "type": "possible_image_table",
                "page": rec["page"],
                "reason": "Table caption found on page with embedded image(s) and no extracted table structure; inspect rendered page.",
            })

    blocks, continuation_warnings = merge_cross_page(blocks)
    try:
        units = build_units(blocks, args.id_prefix, source_type)
    except ValueError as exc:
        return fail(4, str(exc), "Inspect the preserved extracted text, correct segmentation explicitly, and rerun in a fresh output directory.")

    candidate_terms = extract_candidate_terms(units)
    kind_counts = Counter(unit["kind"] for unit in units)
    empty_pages = [page["page"] for page in pages if page["char_count"] == 0]
    no_usable_text = not units or all(page["char_count"] == 0 for page in pages)
    empty_plain_text = parser == "utf8_text" and not raw_path.read_text(encoding="utf-8").strip()
    if empty_plain_text:
        fatal_error = "source text is empty"
        handoff = "Provide nonempty UTF-8 source text; OCR is not applicable to an empty text file."
    elif no_usable_text:
        fatal_error = "no usable text units"
        handoff = "Inspect rendered PDF pages and use available OCR; mark unreadable pages for manual transcription."
    else:
        fatal_error = ""
        handoff = ""

    manifest = {
        "tool": "prepare_source.py",
        "version": VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source_name": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "source_type": source_type,
        "parser": parser,
        "status": "failed" if no_usable_text else "success",
        "exit_code": 2 if no_usable_text else 0,
        "handoff": handoff,
        "layout_mode": bool(args.layout),
        "first_page": first_page,
        "page_count": len(pages),
        "paragraph_count": len({unit["paragraph_id"] for unit in units}),
        "unit_count": len(units),
        "kind_counts": dict(sorted(kind_counts.items())),
        "empty_pages": empty_pages,
        "ocr_candidate_pages": ocr_candidate_pages,
        "ocr_attempted_pages": ocr_attempted_pages,
        "ocr_succeeded_pages": ocr_succeeded_pages,
        "visual_inspection_pages": sorted(set(visual_inspection_pages)),
        "parser_warning": parser_warning,
        "warnings": extra_warnings + continuation_warnings + ([{"type": "fatal_extraction_error", "message": fatal_error, "handoff": handoff}] if no_usable_text else []),
        "notes": [
            "For PDF input, page numbers are physical PDF pages; for plain text, they are logical pages separated by form feeds.",
            "Raw extracted text is preserved in extracted.txt and pages.json.",
            "Section and kind labels are heuristic candidates; inspect them before fixing scope.",
        ],
    }
    write_json(out / "pages.json", pages)
    write_jsonl(out / "units.jsonl", units)
    write_json(out / "manifest.json", manifest)
    write_json(out / "candidate_terms.json", candidate_terms)
    print(json.dumps({
        "out": str(out), "parser": parser, "pages": len(pages), "units": len(units),
        "empty_pages": empty_pages, "visual_inspection_pages": manifest["visual_inspection_pages"],
        "candidate_acronyms": len(candidate_terms["acronyms"]),
        "candidate_terms": len(candidate_terms["cross_section_terms"]),
        "status": manifest["status"],
    }, ensure_ascii=False))
    if no_usable_text:
        print(f"ERROR: {fatal_error}; {handoff}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
