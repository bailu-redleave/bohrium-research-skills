#!/usr/bin/env python3
"""Locate verbatim, typographic, or regex evidence across one or more parsed PDFs, tables, and formulas.

Returns exact PDF physical page numbers, block/line IDs, bounding boxes, text layers (original vs OCR),
layer conflict diagnostics, and source SHA-256 verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
sys.dont_write_bytecode = True

import unicodedata
from pathlib import Path
from typing import Any, Sequence

PRINT_LIGATURES = str.maketrans({
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
})


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_for_mode(value: str, match_mode: str) -> str:
    if match_mode == "typography":
        value = value.replace("\u00ad", "")
        value = unicodedata.normalize("NFC", value).translate(PRINT_LIGATURES)
    return " ".join(value.split())


def _select_page_blocks(page: dict[str, Any], text_layer: str) -> list[tuple[str, dict[str, Any]]]:
    active = page.get("blocks", [])
    original = page.get("original_text_blocks_preserved")
    original = original if original is not None else active
    if text_layer == "original":
        return [("original", blk) for blk in original if blk.get("source") != "tesseract_ocr"]
    selected = [
        ("ocr" if blk.get("source") == "tesseract_ocr" else "original", blk)
        for blk in active
    ]
    if text_layer == "both":
        active_ids = {blk["id"] for blk in active}
        selected.extend(("original", blk) for blk in original if blk["id"] not in active_ids)
    return selected


def _is_cjk_char(ch: str) -> bool:
    return bool(ch) and ("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef")


def _build_searchable_stream(
    entries: Sequence[tuple[int, str, dict[str, Any], dict[str, Any]]],
    match_mode: str,
) -> tuple[str, list[tuple[int, int, tuple[int, str, dict[str, Any], dict[str, Any]]]]]:
    """Join lines for search without mutating stored verbatim text.

    In typography mode, line-end English hyphens bridge across lines, columns, or pages,
    and wrapped CJK lines inside the same block join without inserting a spurious space.
    Unrelated blocks remain separated by newlines so adjacent columns are never glued.
    """
    fragments: list[tuple[int, str, Any]] = []
    cursor = 0
    prev_origin: tuple[int, str] | None = None
    for entry in entries:
        pno, _layer, blk, line = entry
        txt = normalize_for_mode(str(line.get("text", "")), match_mode)
        if not txt:
            continue
        origin = (pno, str(blk.get("id", "")))
        prev_txt_str = str(fragments[-1][1]) if (fragments and fragments[-1][2] is not None) else ""
        hyphen_bridge = (
            match_mode == "typography"
            and bool(prev_txt_str)
            and prev_txt_str.endswith("-")
            and not prev_txt_str.endswith("--")
            and txt[:1].isalpha()
        )
        cjk_wrap_join = (
            origin == prev_origin
            and bool(prev_txt_str)
            and _is_cjk_char(prev_txt_str[-1])
            and _is_cjk_char(txt[0])
        )
        if hyphen_bridge:
            st, prev_txt, prev_entry = fragments[-1]
            fragments[-1] = (st, prev_txt[:-1], prev_entry)
            cursor -= 1
        elif cjk_wrap_join:
            pass
        elif fragments:
            sep = " " if origin == prev_origin else "\n"
            fragments.append((cursor, sep, None))
            cursor += 1
        fragments.append((cursor, txt, entry))
        cursor += len(txt)
        prev_origin = origin

    parts: list[str] = []
    spans: list[tuple[int, int, tuple[int, str, dict[str, Any], dict[str, Any]]]] = []
    for st, txt, entry in fragments:
        if entry is not None:
            spans.append((st, st + len(txt), entry))
        parts.append(txt)
    return "".join(parts), spans


def _compile_pattern(quote: str, match_mode: str) -> re.Pattern[str]:
    if match_mode == "regex":
        try:
            return re.compile(quote, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"Invalid regex pattern: {exc}") from exc
    q = normalize_for_mode(quote, match_mode)
    if not q:
        raise ValueError("quote must contain text")
    return re.compile(re.escape(q), re.IGNORECASE)


def find_quotes(
    document: dict[str, Any],
    quote: str,
    first_page: int = 1,
    last_page: int | None = None,
    limit: int = 25,
    text_layer: str = "active",
    match_mode: str = "literal",
) -> dict[str, Any]:
    pattern = _compile_pattern(quote, match_mode)
    src = document.get("source") or {}
    source_sha = src.get("sha256")
    source_file = src.get("file_name")

    # Separate streams by text layer so original and OCR lines are never merged into one match
    by_layer_entries: dict[str, list[tuple[int, str, dict[str, Any], dict[str, Any]]]] = {}
    dual_layer_pages: set[int] = set()

    for page in document.get("pages", []):
        pno = int(page["page"])
        if pno < first_page or (last_page is not None and pno > last_page):
            continue
        if page.get("original_text_blocks_preserved") is not None and any(
            b.get("source") == "tesseract_ocr" for b in page.get("blocks", [])
        ):
            dual_layer_pages.add(pno)

        # Follow reading_order when available for accurate cross-block hyphen bridging
        selected = _select_page_blocks(page, text_layer)
        order_rank = {bid: idx for idx, bid in enumerate(page.get("reading_order", []))}
        selected.sort(key=lambda pair: (0 if pair[0] == "ocr" else 1, order_rank.get(pair[1]["id"], 10**6)))

        for layer, blk in selected:
            if blk.get("type") != "text":
                continue
            for line in blk.get("lines", []):
                by_layer_entries.setdefault(layer, []).append((pno, layer, blk, line))

    hits: list[dict[str, Any]] = []
    total = 0
    matched_layers_by_page: dict[int, set[str]] = {}

    for layer, entries in by_layer_entries.items():
        blob, spans = _build_searchable_stream(entries, match_mode)
        for match in pattern.finditer(blob):
            selected_spans = [item for item in spans if item[0] < match.end() and item[1] > match.start()]
            if not selected_spans:
                continue
            total += 1
            first_pno, first_layer, first_blk, _ = selected_spans[0][2]
            pages_hit = list(dict.fromkeys(item[2][0] for item in selected_spans))
            for pg in pages_hit:
                matched_layers_by_page.setdefault(pg, set()).add(layer)
            if len(hits) >= limit:
                continue
            hits.append({
                "source_file": source_file,
                "source_sha256": source_sha,
                "pdf_page": first_pno,
                "continued_on_pages": pages_hit[1:],
                "block_id": first_blk["id"],
                "block_ids": list(dict.fromkeys(item[2][2]["id"] for item in selected_spans)),
                "role": first_blk.get("role"),
                "source": first_blk.get("source"),
                "text_layer": first_layer,
                "quote": match.group(),
                "lines": [
                    {
                        "line_id": item[2][3]["id"],
                        "pdf_page": item[2][0],
                        "bbox": item[2][3]["bbox"],
                        "text": item[2][3]["text"],
                        **({"rich_text": item[2][3]["rich_text"]} if item[2][3].get("rich_text") and item[2][3]["rich_text"] != item[2][3]["text"] else {}),
                    }
                    for item in selected_spans
                ],
            })

    # Detect OCR vs native layer conflicts when searching both layers
    layer_conflicts: list[dict[str, Any]] = []
    if text_layer == "both":
        for pg in sorted(dual_layer_pages):
            present = matched_layers_by_page.get(pg, set())
            if present and present != {"ocr", "original"}:
                missing = sorted({"ocr", "original"} - present)
                layer_conflicts.append({
                    "pdf_page": pg,
                    "present_in": sorted(present),
                    "absent_from": missing,
                    "note": "Quote matched in one text layer but not the other; inspect rendered page.",
                })

    return {
        "source_file": source_file,
        "source_sha256": source_sha,
        "query": quote,
        "text_layer": text_layer,
        "match_mode": match_mode,
        "match_count": total,
        "truncated": total > len(hits),
        "matches": hits,
        "layer_conflicts": layer_conflicts,
    }


def find_in_tables(tables: Sequence[dict[str, Any]], quote: str, match_mode: str, limit: int = 25) -> list[dict[str, Any]]:
    pattern = _compile_pattern(quote, match_mode)
    hits: list[dict[str, Any]] = []
    for tbl in tables:
        for cell in tbl.get("cell_objects") or []:
            val = cell.get("value")
            if val is None:
                continue
            searchable = normalize_for_mode(str(val), match_mode)
            if pattern.search(searchable):
                hits.append({
                    "table_id": tbl["id"],
                    "table_number": tbl.get("table_number"),
                    "pdf_page": tbl["page"],
                    "row": cell["row"],
                    "column": cell["column"],
                    "value": val,
                    "bbox": cell.get("bbox"),
                    "source_line_ids": cell.get("source_line_ids", []),
                })
                if len(hits) >= limit:
                    return hits
    return hits


def find_in_formulas(formulas: Sequence[dict[str, Any]], quote: str, match_mode: str, limit: int = 25) -> list[dict[str, Any]]:
    pattern = _compile_pattern(quote, match_mode)
    hits: list[dict[str, Any]] = []
    for f in formulas:
        haystack = " | ".join(
            str(f.get(k) or "") for k in ("equation_number", "text", "rich_text", "latex_candidate")
        )
        if pattern.search(normalize_for_mode(haystack, match_mode)):
            hits.append({
                "formula_id": f["id"],
                "equation_number": f.get("equation_number"),
                "pdf_page": f["page"],
                "source_line_id": f.get("source_line_id"),
                "text": f.get("text"),
                "latex_candidate": f.get("latex_candidate"),
                "glyph_risk": f.get("glyph_risk"),
                "bbox": f.get("bbox"),
            })
            if len(hits) >= limit:
                return hits
    return hits


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document", required=True, action="append", type=Path, help="Path(s) to parse_pdf.py document.json (repeatable for multi-PDF search)")
    parser.add_argument("--quote", required=True, help="Text or regex pattern to locate")
    parser.add_argument("--first-page", type=int, default=1)
    parser.add_argument("--last-page", type=int)
    parser.add_argument("--limit", type=int, default=25, help="Maximum anchors to emit per document")
    parser.add_argument("--match-mode", choices=("literal", "typography", "regex"), default="literal", help="literal (default), typography (ligatures/hyphens/dashes), or regex")
    parser.add_argument("--text-layer", choices=("active", "original", "both"), default="active")
    parser.add_argument("--source-pdf", action="append", type=Path, help="Verify indexed PDF SHA-256 against original file(s)")
    parser.add_argument("--tables", type=Path, help="Optional tables.json to also locate table cell matches")
    parser.add_argument("--formulas", type=Path, help="Optional formulas.json to also locate formula matches")
    args = parser.parse_args(argv)

    if args.first_page < 1 or (args.last_page is not None and args.last_page < args.first_page) or args.limit < 1:
        parser.error("require positive limit and a valid one-based page range")

    try:
        pdf_hashes: dict[str, str] = {}
        pdf_list = args.source_pdf or []
        for sp in pdf_list:
            pdf_hashes[sp.name] = sha256_file(sp)

        results: list[dict[str, Any]] = []
        for idx, doc_path in enumerate(args.document):
            document = json.loads(doc_path.read_text(encoding="utf-8-sig"))
            doc_sha = document["source"]["sha256"]
            verified = False
            if pdf_list:
                if len(pdf_list) == len(args.document):
                    expected_sha = sha256_file(pdf_list[idx])
                    if expected_sha != doc_sha:
                        raise ValueError(f"source PDF SHA-256 differs from the document index ({doc_path.name})")
                    verified = True
                else:
                    if doc_sha not in pdf_hashes.values():
                        raise ValueError(f"source PDF SHA-256 differs from the document index ({doc_path.name})")
                    verified = True

            res = find_quotes(document, args.quote, args.first_page, args.last_page, args.limit, args.text_layer, args.match_mode)
            res["source_pdf_verified"] = verified
            results.append(res)

        if len(results) == 1:
            output: dict[str, Any] = results[0]
        else:
            all_matches = [m for r in results for m in r["matches"]]
            all_conflicts = [c for r in results for c in r["layer_conflicts"]]
            output = {
                "query": args.quote,
                "text_layer": args.text_layer,
                "match_mode": args.match_mode,
                "document_count": len(results),
                "source_pdf_verified": all(r["source_pdf_verified"] for r in results) if pdf_list else False,
                "match_count": sum(r["match_count"] for r in results),
                "truncated": any(r["truncated"] for r in results),
                "matches": all_matches,
                "layer_conflicts": all_conflicts,
                "per_document": [
                    {"source_file": r["source_file"], "source_sha256": r["source_sha256"], "match_count": r["match_count"]}
                    for r in results
                ],
            }

        if args.tables:
            tables_data = json.loads(args.tables.read_text(encoding="utf-8-sig"))
            output["table_matches"] = find_in_tables(tables_data, args.quote, args.match_mode, args.limit)
        if args.formulas:
            formulas_data = json.loads(args.formulas.read_text(encoding="utf-8-sig"))
            output["formula_matches"] = find_in_formulas(formulas_data, args.quote, args.match_mode, args.limit)

    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Cannot locate evidence: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
