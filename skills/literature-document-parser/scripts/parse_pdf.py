#!/usr/bin/env python3
"""Parse scientific PDFs into reading-ordered, structure-rich, source-anchored JSON and Markdown.

Backends: PyMuPDF when installed, otherwise Poppler pdftotext -bbox-layout.
Hybrid tables: PyMuPDF find_tables + Booktabs vector-rule detector + optional pdfplumber + borderless fallback.
Optional OCR: PyMuPDF/pdftoppm + Pillow/NumPy scan preprocessing + Tesseract CLI.
No network access, shell interpolation, or PDF-content execution is used.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Sequence

# Ensure sibling modules in scripts/ are importable regardless of current working directory
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from export_engine import build_structured_paper, render_clean_paper_markdown
from formula_engine import (
    enrich_lines_with_rich_text,
    extract_formulas,
    formulas_markdown,
    merge_colinear_script_lines,
)
from layout_engine import (
    classify_running_and_margin_blocks,
    detect_column_gutters,
    link_paragraphs_and_continuations,
    order_page_blocks,
    split_cross_column_blocks,
)
from ocr_engine import apply_ocr, classify_page_quality
from pdf_utils import (
    SCHEMA_VERSION,
    VERSION,
    ParseError,
    as_float,
    bbox_round,
    bbox_union,
    box_center,
    import_pymupdf,
    join_positioned_words,
    nonempty_count,
    point_in_box,
    sha256_file,
    suppress_stdout,
    tool_version,
    transformed_bbox,
    transformed_point,
    write_json,
)
from structure_engine import (
    build_sections_and_references,
    classify_captions_and_headings,
    detect_footnotes,
    extract_front_matter,
    extract_vector_figure_regions,
)
from table_engine import (
    TABLE_CAPTION_RE,
    enrich_table_cells_and_annotations,
    extract_booktabs_tables,
    extract_borderless_caption_tables,
    extract_page_rules,
    extract_with_pdfplumber,
    link_cross_page_tables,
    reconcile_tables,
    render_single_table_markdown,
    tables_markdown,
)


def xml_bbox(element: ET.Element) -> list[float]:
    values = [as_float(element.get(key)) for key in ("xMin", "yMin", "xMax", "yMax")]
    if any(value is None for value in values):
        return [0.0, 0.0, 0.0, 0.0]
    return [float(value) for value in values if value is not None]


def sanitize_span(span: dict[str, Any], fitz: Any, rotation_matrix: Any) -> dict[str, Any]:
    flags = int(span.get("flags", 0) or 0)
    origin = span.get("origin")
    return {
        "text": str(span.get("text", "")),
        "bbox": transformed_bbox(fitz, rotation_matrix, span.get("bbox", [0, 0, 0, 0])),
        "font": span.get("font"),
        "size": round(float(span["size"]), 3) if as_float(span.get("size")) is not None else None,
        "flags": flags,
        "bold": bool(flags & 16),
        "italic": bool(flags & 2),
        "superscript_flag": bool(flags & 1),
        "monospace": bool(flags & 8),
        "origin": transformed_point(fitz, rotation_matrix, origin) if origin else None,
        "color": span.get("color"),
    }


def extract_with_pymupdf(
    pdf_path: Path,
    fitz: Any,
    first_page: int,
    last_page: int | None,
    extract_tables: bool,
) -> tuple[
    list[dict[str, Any]],
    dict[str, Any],
    list[dict[str, Any]],
    dict[int, list[dict[str, Any]]],
    dict[int, list[dict[str, Any]]],
    list[dict[str, Any]],
]:
    try:
        with suppress_stdout():
            document = fitz.open(str(pdf_path))
    except Exception as exc:
        raise ParseError(f"PyMuPDF could not open the PDF: {exc}", 2) from exc
    if getattr(document, "needs_pass", False):
        document.close()
        raise ParseError("The PDF is encrypted and requires a password; no password was supplied.", 4)
    total_pages = int(document.page_count)
    final_page = min(last_page or total_pages, total_pages)
    if first_page > final_page:
        document.close()
        raise ParseError("The requested page range is empty.", 2)

    pages: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    page_rules: dict[int, list[dict[str, Any]]] = {}
    raw_vector_pages: dict[int, tuple[Any, Any, float, float]] = {}
    vector_figures_by_page: dict[int, list[dict[str, Any]]] = {}
    warnings: list[dict[str, Any]] = []
    table_warning_emitted = False

    for page_number in range(first_page, final_page + 1):
        page = document.load_page(page_number - 1)
        rotation = int(getattr(page, "rotation", 0) or 0)
        rotation_matrix = page.rotation_matrix
        direction_matrix = fitz.Matrix(rotation)
        page_w = round(float(page.rect.width), 3)
        page_h = round(float(page.rect.height), 3)
        page_record: dict[str, Any] = {
            "page": page_number,
            "width": page_w,
            "height": page_h,
            "rotation": rotation,
            "coordinate_space": "displayed_page_top_left",
            "extraction": "text",
            "blocks": [],
            "images": [],
            "reading_order": [],
        }
        try:
            raw = page.get_text("dict", sort=False)
        except Exception as exc:
            warnings.append({"code": "page_text_error", "page": page_number, "message": str(exc)})
            raw = {"blocks": []}

        for raw_block in raw.get("blocks", []):
            if int(raw_block.get("type", 0)) != 0:
                continue
            block_id = f"p{page_number:04d}_b{len(page_record['blocks']) + 1:03d}"
            raw_line_objs: list[dict[str, Any]] = []
            for raw_line in raw_block.get("lines", []):
                spans = [sanitize_span(span, fitz, rotation_matrix) for span in raw_line.get("spans", [])]
                if not spans:
                    continue
                direction = list(raw_line["dir"]) if raw_line.get("dir") else None
                if direction:
                    direction = transformed_point(fitz, direction_matrix, direction)
                raw_line_objs.append({
                    "bbox": transformed_bbox(fitz, rotation_matrix, raw_line.get("bbox", [0, 0, 0, 0])),
                    # Preserve PyMuPDF native verbatim span concatenation (never split words at kerning/style changes!)
                    "text": "".join(span["text"] for span in spans),
                    "spans": spans,
                    "dir": direction,
                    "wmode": raw_line.get("wmode"),
                })
            # Merge superscript/subscript micro-lines broken onto separate line entries by PyMuPDF
            merged_lines = merge_colinear_script_lines(raw_line_objs)
            final_lines: list[dict[str, Any]] = []
            for idx_ln, ln in enumerate(merged_lines, 1):
                ln["id"] = f"{block_id}_l{idx_ln:02d}"
                final_lines.append(ln)

            if not final_lines:
                continue
            block: dict[str, Any] = {
                "id": block_id,
                "type": "text",
                "bbox": transformed_bbox(fitz, rotation_matrix, raw_block.get("bbox", [0, 0, 0, 0])),
                "source": "pdf_text_layer",
                "role": "body",
                "lines": final_lines,
                "text": "\n".join(ln["text"] for ln in final_lines),
            }
            block["character_count"] = nonempty_count(block["text"])
            page_record["blocks"].append(block)

        try:
            image_info = page.get_image_info(hashes=False, xrefs=True)
        except Exception as exc:
            image_info = []
            warnings.append({"code": "image_extraction_error", "page": page_number, "message": str(exc)})

        for index, info in enumerate(image_info, 1):
            image = {
                "id": f"p{page_number:04d}_i{index:03d}",
                "page": page_number,
                "bbox": transformed_bbox(fitz, rotation_matrix, info.get("bbox", [0, 0, 0, 0])),
                "width_px": info.get("width"),
                "height_px": info.get("height"),
                "xref": info.get("xref"),
                "colorspace": info.get("cs-name"),
            }
            page_record["images"].append(image)
            page_record["blocks"].append({
                "id": image["id"],
                "type": "image",
                "bbox": image["bbox"],
                "source": "pdf_image",
                "role": "image",
                "lines": [],
                "text": "",
                "character_count": 0,
            })

        page_record["character_count"] = sum(b["character_count"] for b in page_record["blocks"])

        # Extract vector rules (used by booktabs tables, stacked fractions, and footnote rules)
        rules = extract_page_rules(page, fitz, rotation_matrix)
        page_rules[page_number] = rules

        # PyMuPDF built-in table finder (wrapped in suppress_stdout so stdout stays pure JSON!)
        if extract_tables:
            try:
                finder = getattr(page, "find_tables")
                with suppress_stdout():
                    found = finder()
            except AttributeError:
                if not table_warning_emitted:
                    warnings.append({"code": "table_engine_unavailable", "message": "This PyMuPDF version has no Page.find_tables()."})
                    table_warning_emitted = True
            except Exception as exc:
                warnings.append({"code": "table_extraction_error", "page": page_number, "message": str(exc)})
            else:
                for table_index, table in enumerate(found.tables, 1):
                    try:
                        rows = table.extract()
                        row_cnt = int(getattr(table, "row_count", len(rows)))
                        col_cnt = int(getattr(table, "col_count", max((len(r) for r in rows), default=0)))
                        # Discard degenerate 1x1 framed boxes (commonly boxed abstracts/figures/theorems)
                        if row_cnt <= 1 and col_cnt <= 1:
                            continue
                        # PyMuPDF Page.find_tables() already returns bbox & cell rects in displayed (rotated) coordinates
                        table_bbox = bbox_round(table.bbox)
                        header = getattr(table, "header", None)
                        tables.append({
                            "id": f"p{page_number:04d}_pm{table_index:02d}",
                            "page": page_number,
                            "bbox": table_bbox,
                            "coordinate_space": "displayed_page_top_left",
                            "engine": "pymupdf.find_tables",
                            "row_count": row_cnt,
                            "column_count": col_cnt,
                            "header_row_count": 1 if (header and getattr(header, "names", None)) else 0,
                            "rows": rows,
                            "cells": [
                                bbox_round(cell) if cell else None
                                for row in table.rows for cell in row.cells
                            ],
                            "header": {
                                "external": bool(getattr(header, "external", False)),
                                "names": list(getattr(header, "names", [])),
                            } if header else None,
                            "source_line_ids": [],
                            "verification": "engine_extracted_requires_visual_check",
                        })
                    except Exception as exc:
                        warnings.append({"code": "table_extraction_error", "page": page_number, "table_index": table_index, "message": str(exc)})

        raw_vector_pages[page_number] = (page, rotation_matrix, page_w, page_h)
        pages.append(page_record)

    # Extract booktabs tables BEFORE closing document so vector figure extraction can exclude them cleanly
    if extract_tables:
        booktabs_all: list[dict[str, Any]] = []
        for page_rec in pages:
            pno = int(page_rec["page"])
            booktabs_all.extend(extract_booktabs_tables(page_rec, page_rules.get(pno, [])))
        tables = reconcile_tables(tables, booktabs_all)

    # Extract non-table vector figure regions while document pages are still open
    table_boxes_by_page: dict[int, list[list[float]]] = {}
    for tbl in tables:
        table_boxes_by_page.setdefault(int(tbl["page"]), []).append(tbl["bbox"])
    for pno, (pg, rmat, pw, ph) in raw_vector_pages.items():
        vfigs = extract_vector_figure_regions(pg, fitz, rmat, pno, pw, ph, table_boxes_by_page.get(pno, []))
        if vfigs:
            vector_figures_by_page[pno] = vfigs

    metadata = {str(key): value for key, value in (document.metadata or {}).items() if value not in (None, "")}
    source = {
        "backend": "pymupdf",
        "backend_version": getattr(fitz, "__version__", getattr(fitz, "VersionBind", "unknown")),
        "metadata": metadata,
        "pdf_page_count": total_pages,
        "coordinate_space": "displayed_page_top_left",
    }
    document.close()
    return pages, source, tables, page_rules, vector_figures_by_page, warnings


def extract_with_pdftotext(
    pdf_path: Path,
    executable: str,
    first_page: int,
    last_page: int | None,
    temporary_root: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    xhtml_path = temporary_root / "bbox.xhtml"
    command = [executable, "-bbox-layout", "-enc", "UTF-8", "-f", str(first_page)]
    if last_page is not None:
        command.extend(["-l", str(last_page)])
    command.extend([str(pdf_path), str(xhtml_path)])
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240, check=False)
    if result.returncode != 0 or not xhtml_path.exists():
        message = (result.stderr or result.stdout or "pdftotext did not create an output file").strip()
        if "password" in message.lower() or "encrypted" in message.lower():
            raise ParseError(f"The PDF is encrypted or password protected: {message}", 4)
        raise ParseError(f"pdftotext failed with exit code {result.returncode}: {message}", 2)
    try:
        root = ET.parse(xhtml_path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ParseError(f"Could not parse pdftotext bounding-box output: {exc}", 5) from exc
    xml_pages = root.findall(".//{*}page")
    if not xml_pages:
        raise ParseError("No pages were found in pdftotext output.", 5)

    pages: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for offset, xml_page in enumerate(xml_pages):
        page_number = first_page + offset
        page_record: dict[str, Any] = {
            "page": page_number,
            "width": round(as_float(xml_page.get("width")) or 0.0, 3),
            "height": round(as_float(xml_page.get("height")) or 0.0, 3),
            "rotation": None,
            "coordinate_space": "displayed_page_top_left",
            "extraction": "text",
            "blocks": [],
            "images": [],
            "reading_order": [],
        }
        for xml_block in xml_page.findall(".//{*}block"):
            block_id = f"p{page_number:04d}_b{len(page_record['blocks']) + 1:03d}"
            block: dict[str, Any] = {
                "id": block_id,
                "type": "text",
                "bbox": bbox_round(xml_bbox(xml_block)),
                "source": "pdftotext_bbox_layout",
                "role": "body",
                "lines": [],
            }
            for xml_line in xml_block.findall(".//{*}line"):
                words: list[dict[str, Any]] = []
                for xml_word in xml_line.findall(".//{*}word"):
                    words.append({"text": "".join(xml_word.itertext()), "bbox": bbox_round(xml_bbox(xml_word))})
                line_box = bbox_round(xml_bbox(xml_line))
                block["lines"].append({
                    "id": f"{block_id}_l{len(block['lines']) + 1:02d}",
                    "bbox": line_box,
                    "text": join_positioned_words(words),
                    "spans": [
                        {"text": word["text"], "bbox": word["bbox"], "font": None, "size": None, "kind": "word"}
                        for word in words
                    ],
                    "dir": None,
                    "wmode": None,
                })
            block["text"] = "\n".join(ln["text"] for ln in block["lines"])
            block["character_count"] = nonempty_count(block["text"])
            if block["lines"]:
                page_record["blocks"].append(block)
        page_record["character_count"] = sum(b["character_count"] for b in page_record["blocks"])
        pages.append(page_record)

    source = {
        "backend": "pdftotext_bbox_layout",
        "backend_version": tool_version("pdftotext") or "unknown",
        "metadata": {},
        "pdf_page_count": len(xml_pages) if first_page == 1 and last_page is None else None,
        "last_extracted_page": first_page + len(xml_pages) - 1,
        "page_count_note": "pdf_page_count is null for a bounded page range; last_extracted_page is always the final selected page.",
        "coordinate_space": "displayed_page_top_left",
        "rotation_note": "Poppler returns displayed-page coordinates; the original rotation flag is not retained by this backend.",
    }
    return pages, source, warnings


def import_pdfplumber() -> Any | None:
    try:
        import pdfplumber  # type: ignore
        return pdfplumber
    except ImportError:
        return None


def extract_with_pdfplumber_document(
    pdf_path: Path,
    pdfplumber_mod: Any,
    first_page: int,
    last_page: int | None,
    extract_tables: bool,
) -> tuple[
    list[dict[str, Any]],
    dict[str, Any],
    list[dict[str, Any]],
    dict[int, list[dict[str, Any]]],
    list[dict[str, Any]],
]:
    """Tier-2 text+font+rules extraction via pdfplumber when PyMuPDF is absent."""
    try:
        doc = pdfplumber_mod.open(str(pdf_path))
    except Exception as exc:
        msg = str(exc)
        if "password" in msg.lower() or "encrypt" in msg.lower():
            raise ParseError(f"The PDF is encrypted or password protected: {msg}", 4) from exc
        raise ParseError(f"pdfplumber could not open the PDF: {msg}", 2) from exc

    pages: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    page_rules: dict[int, list[dict[str, Any]]] = {}
    warnings: list[dict[str, Any]] = []

    try:
        total_pages = len(doc.pages)
        final_page = min(last_page or total_pages, total_pages)
        if first_page > final_page:
            raise ParseError("The requested page range is empty.", 2)

        for page_number in range(first_page, final_page + 1):
            page = doc.pages[page_number - 1]
            pw = round(float(page.width), 3)
            ph = round(float(page.height), 3)
            page_record: dict[str, Any] = {
                "page": page_number,
                "width": pw,
                "height": ph,
                "rotation": int(getattr(page, "rotation", 0) or 0),
                "coordinate_space": "displayed_page_top_left",
                "extraction": "text",
                "blocks": [],
                "images": [],
                "reading_order": [],
            }

            words = page.extract_words(extra_attrs=["fontname", "size"]) or []
            # Cluster words into visual lines by y-overlap / midpoint, then group adjacent lines into blocks
            words.sort(key=lambda w: ((float(w["top"]) + float(w["bottom"])) / 2.0, float(w["x0"])))
            line_groups: list[list[dict[str, Any]]] = []
            for w in words:
                wt, wb = float(w["top"]), float(w["bottom"])
                wcy = (wt + wb) / 2.0
                placed = False
                for grp in reversed(line_groups[-4:]):
                    gt = min(float(x["top"]) for x in grp)
                    gb = max(float(x["bottom"]) for x in grp)
                    gcy = (gt + gb) / 2.0
                    if min(wb, gb) - max(wt, gt) >= 0.3 * min(max(1.0, wb - wt), max(1.0, gb - gt)) or abs(wcy - gcy) <= 3.5:
                        grp.append(w)
                        placed = True
                        break
                if not placed:
                    line_groups.append([w])

            raw_lines: list[dict[str, Any]] = []
            for grp in line_groups:
                grp.sort(key=lambda x: float(x["x0"]))
                spans = [
                    {
                        "text": str(w.get("text", "")),
                        "bbox": bbox_round([float(w["x0"]), float(w["top"]), float(w["x1"]), float(w["bottom"])]),
                        "font": w.get("fontname"),
                        "size": round(float(w["size"]), 3) if as_float(w.get("size")) is not None else None,
                        "flags": 0,
                        "bold": "bold" in str(w.get("fontname") or "").lower(),
                        "italic": "italic" in str(w.get("fontname") or "").lower() or "oblique" in str(w.get("fontname") or "").lower(),
                        "superscript_flag": False,
                        "origin": [round(float(w["x0"]), 3), round(float(w["bottom"]), 3)],
                    }
                    for w in grp
                ]
                raw_lines.append({
                    "bbox": bbox_union([s["bbox"] for s in spans]),
                    "text": join_positioned_words(spans),
                    "spans": spans,
                    "dir": None,
                    "wmode": None,
                })

            # Group consecutive lines into blocks when vertically close and horizontally overlapping
            block_groups: list[list[dict[str, Any]]] = []
            for ln in raw_lines:
                lx0, ly0, lx1, ly1 = ln["bbox"]
                lh = max(4.0, ly1 - ly0)
                if block_groups:
                    prev_ln = block_groups[-1][-1]
                    px0, py0, px1, py1 = prev_ln["bbox"]
                    x_ov = min(lx1, px1) - max(lx0, px0)
                    if -2.0 <= ly0 - py1 <= max(8.0, lh * 0.95) and x_ov > 0:
                        block_groups[-1].append(ln)
                        continue
                block_groups.append([ln])

            for b_idx, b_lines in enumerate(block_groups, 1):
                bid = f"p{page_number:04d}_b{b_idx:03d}"
                for l_idx, ln in enumerate(b_lines, 1):
                    ln["id"] = f"{bid}_l{l_idx:02d}"
                blk_text = "\n".join(ln["text"] for ln in b_lines)
                page_record["blocks"].append({
                    "id": bid,
                    "type": "text",
                    "bbox": bbox_union([ln["bbox"] for ln in b_lines]),
                    "source": "pdfplumber_words",
                    "role": "body",
                    "lines": b_lines,
                    "text": blk_text,
                    "character_count": nonempty_count(blk_text),
                })

            for img_idx, im in enumerate(getattr(page, "images", []) or [], 1):
                ibox = bbox_round([float(im.get("x0", 0)), float(im.get("top", 0)), float(im.get("x1", 0)), float(im.get("bottom", 0))])
                img_rec = {"id": f"p{page_number:04d}_i{img_idx:03d}", "page": page_number, "bbox": ibox, "width_px": im.get("width"), "height_px": im.get("height")}
                page_record["images"].append(img_rec)
                page_record["blocks"].append({"id": img_rec["id"], "type": "image", "bbox": ibox, "source": "pdf_image", "role": "image", "lines": [], "text": "", "character_count": 0})

            page_record["character_count"] = sum(b["character_count"] for b in page_record["blocks"])

            # Extract horizontal/vertical rules from pdfplumber lines & rects for Booktabs tables
            rules: list[dict[str, Any]] = []
            for ln in getattr(page, "lines", []) or []:
                rx0, ry0, rx1, ry1 = float(ln["x0"]), float(ln["top"]), float(ln["x1"]), float(ln["bottom"])
                rw, rh = abs(rx1 - rx0), abs(ry1 - ry0)
                if rw >= 6.0 and rh <= 4.0:
                    rules.append({"orientation": "horizontal", "bbox": bbox_round([rx0, ry0, rx1, ry1]), "width": round(rw, 3), "y": round((ry0 + ry1) / 2.0, 3)})
                elif rh >= 6.0 and rw <= 4.0:
                    rules.append({"orientation": "vertical", "bbox": bbox_round([rx0, ry0, rx1, ry1]), "height": round(rh, 3), "x": round((rx0 + rx1) / 2.0, 3)})
            for rc in getattr(page, "rects", []) or []:
                rx0, ry0, rx1, ry1 = float(rc["x0"]), float(rc["top"]), float(rc["x1"]), float(rc["bottom"])
                rw, rh = abs(rx1 - rx0), abs(ry1 - ry0)
                if rw >= 6.0 and rh <= 4.0:
                    rules.append({"orientation": "horizontal", "bbox": bbox_round([rx0, ry0, rx1, ry1]), "width": round(rw, 3), "y": round((ry0 + ry1) / 2.0, 3)})
                elif rw >= 120.0 and 8.0 <= rh <= 38.0:
                    fill = rc.get("non_stroking_color")
                    if isinstance(fill, (tuple, list)) and fill and any(float(c) < 0.98 for c in fill):
                        rules.append({"orientation": "horizontal", "bbox": bbox_round([rx0, ry0, rx1, ry0 + 0.5]), "width": round(rw, 3), "y": round(ry0, 3), "from_shading": True})
                        rules.append({"orientation": "horizontal", "bbox": bbox_round([rx0, ry1 - 0.5, rx1, ry1]), "width": round(rw, 3), "y": round(ry1, 3), "from_shading": True})
            page_rules[page_number] = rules

            if extract_tables:
                try:
                    for t_idx, tbl in enumerate(page.find_tables(), 1):
                        rows = tbl.extract()
                        row_cnt = len(rows)
                        col_cnt = max((len(r) for r in rows), default=0)
                        if row_cnt <= 1 and col_cnt <= 1:
                            continue
                        tables.append({
                            "id": f"p{page_number:04d}_pl{t_idx:02d}",
                            "page": page_number,
                            "bbox": bbox_round(tbl.bbox),
                            "coordinate_space": "displayed_page_top_left",
                            "engine": "pdfplumber.find_tables",
                            "row_count": row_cnt,
                            "column_count": col_cnt,
                            "header_row_count": 1 if row_cnt >= 2 else 0,
                            "rows": rows,
                            "cells": [bbox_round(cell) if cell else None for row in tbl.rows for cell in row.cells],
                            "header": None,
                            "source_line_ids": [],
                            "verification": "engine_extracted_requires_visual_check",
                        })
                except Exception as exc:
                    warnings.append({"code": "table_extraction_error", "page": page_number, "message": str(exc)})
            pages.append(page_record)

        if extract_tables:
            bt_all: list[dict[str, Any]] = []
            for pg_rec in pages:
                bt_all.extend(extract_booktabs_tables(pg_rec, page_rules.get(int(pg_rec["page"]), [])))
            tables = reconcile_tables(tables, bt_all)

        metadata = {str(k): v for k, v in (doc.metadata or {}).items() if v not in (None, "")}
        source = {
            "backend": "pdfplumber",
            "backend_version": getattr(pdfplumber_mod, "__version__", "unknown"),
            "metadata": metadata,
            "pdf_page_count": total_pages,
            "coordinate_space": "displayed_page_top_left",
        }
        return pages, source, tables, page_rules, warnings
    finally:
        doc.close()


def table_caption_pages(pages: Sequence[dict[str, Any]]) -> list[int]:
    return [
        int(page["page"])
        for page in pages
        for block in page["blocks"]
        if block["type"] == "text" and TABLE_CAPTION_RE.match(block["text"])
    ]


def table_caption_deficit_pages(pages: Sequence[dict[str, Any]], tables: Sequence[dict[str, Any]]) -> list[int]:
    caption_counts: dict[int, int] = {}
    for pno in table_caption_pages(pages):
        caption_counts[pno] = caption_counts.get(pno, 0) + 1
    table_counts: dict[int, int] = {}
    for tbl in tables:
        pno = int(tbl["page"])
        table_counts[pno] = table_counts.get(pno, 0) + 1
    return sorted(pno for pno, cnt in caption_counts.items() if table_counts.get(pno, 0) < cnt)


def table_error_pages(warnings: Sequence[dict[str, Any]]) -> set[int]:
    return {
        int(w["page"])
        for w in warnings
        if w.get("code") in ("table_extraction_error", "pdfplumber_error") and w.get("page") is not None
    }


def replacement_glyph_warnings(pages: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    for page in pages:
        bad_lines = [
            ln["id"]
            for blk in page["blocks"]
            if blk["type"] == "text"
            for ln in blk.get("lines", [])
            if ln.get("glyph_risk") == "replacement_glyph" or "\ufffd" in ln["text"] or "\x00" in ln["text"]
        ]
        if bad_lines:
            warnings.append({"code": "replacement_or_null_glyph", "page": page["page"], "lines": bad_lines})
    return warnings


def document_markdown(document: dict[str, Any], tables: Sequence[dict[str, Any]]) -> str:
    """Render clean reading-ordered Markdown with preserved scripts, in-flow tables, and compact anchors."""
    src = document["source"]
    meta = document.get("paper_metadata") or {}
    table_by_id = {t["id"]: t for t in tables}

    output = [
        f"# {meta.get('title') or src['file_name']}",
        "",
        f"<!-- source_file: {src['file_name']}; source_sha256: {src['sha256']}; backend: {src['backend']}; parser: {VERSION} -->",
        "",
    ]
    if meta.get("authors"):
        output.append("**Authors:** " + " | ".join(meta["authors"]))
    if meta.get("affiliations"):
        output.append("**Affiliations:** " + " | ".join(meta["affiliations"]))
    if meta.get("doi"):
        output.append(f"**DOI:** `{meta['doi']}`")
    if meta.get("arxiv_id"):
        output.append(f"**arXiv:** `{meta['arxiv_id']}`")
    if meta.get("keywords"):
        output.append("**Keywords:** " + ", ".join(meta["keywords"]))
    if any(meta.get(k) for k in ("authors", "affiliations", "doi", "arxiv_id", "keywords")):
        output.append("")

    running: list[str] = []
    watermarks: list[str] = []

    for page in document["pages"]:
        pno = page["page"]
        cols = page.get("column_count_detected", 1)
        ptype = (page.get("page_quality") or {}).get("page_type", "born_digital")
        output.extend([f"<!-- PDF page {pno} | columns: {cols} | type: {ptype} -->", f"## PDF Page {pno}", ""])
        block_by_id = {b["id"]: b for b in page["blocks"]}
        noted_tables: set[str] = set()
        page_footnotes: list[str] = []

        for bid in page["reading_order"]:
            blk = block_by_id[bid]
            # Never suppress/delete text blocks from document.md (zero data-loss guarantee).
            # Emit a pointer to tables.md the first time a table's region is encountered.
            tid = blk.get("in_table_id")
            if tid and tid in table_by_id and tid not in noted_tables:
                noted_tables.add(tid)
                tbl = table_by_id[tid]
                output.append(f"<!-- Table {tid} extracted ({tbl['row_count']}x{tbl['column_count']}, {tbl['engine']}); see tables.md / tables.json -->")

            if blk["type"] == "image":
                output.extend([f"<!-- {blk['id']} | p{pno} | role:image | bbox:{blk['bbox']} -->", f"**Embedded image `{blk['id']}`** (bbox `{blk['bbox']}`; no semantic interpretation applied).", ""])
                continue

            role = blk.get("role", "body")
            display_text = blk["rich_text"] if (blk.get("has_scripts") or blk.get("glyph_risk") == "symbol_font_decoded") else blk["text"]
            if role == "footnote":
                page_footnotes.append(f"- `{blk['id']}` (bbox `{blk['bbox']}`): {display_text.replace(chr(10), ' ')}")
                continue

            tag = f"<!-- {blk['id']} | p{pno} | role:{role} | bbox:{blk['bbox']} -->"
            output.append(tag)
            if role == "title":
                output.append("# " + display_text.replace("\n", " "))
            elif role == "heading":
                level = min(6, max(2, int(blk.get("heading_level", 1)) + 1))
                output.append("#" * level + " " + display_text.replace("\n", " "))
            elif role == "formula":
                output.append(f"> **[Formula `{blk['id']}`]** `{display_text.replace(chr(10), ' ')}`")
            elif role == "table_footnote":
                output.append(f"*[Table note `{blk['id']}`] {display_text.replace(chr(10), ' ')}*")
            else:
                output.append("  \n".join(display_text.splitlines()))
            output.append("")

        # Keep page-local footnotes directly on the same page so they stay in context
        if page_footnotes:
            output.extend([f"### Page {pno} Footnotes", ""] + page_footnotes + [""])

        for blk in page["blocks"]:
            if blk.get("exclude_from_body") and blk["type"] == "text":
                entry = f"- PDF page {pno}, `{blk['id']}`, {blk['role']}, bbox `{blk['bbox']}`: {blk['text'].replace(chr(10), ' | ')}"
                if blk["role"] in ("margin_watermark", "line_number"):
                    watermarks.append(entry)
                else:
                    running.append(entry)

    output.extend(["## Detected Headers and Footers", ""])
    output.extend(running or ["None detected. This does not prove that none are present.", ""])
    if watermarks:
        output.extend(["", "## Margin Watermarks and Line Numbers", ""] + watermarks + [""])
    return "\n".join(output)


def overview_markdown(
    document: dict[str, Any],
    sections: Sequence[dict[str, Any]],
    tables: Sequence[dict[str, Any]],
    logical_tables: Sequence[dict[str, Any]],
    formulas: Sequence[dict[str, Any]],
    figures: Sequence[dict[str, Any]],
    references: Sequence[dict[str, Any]],
    qc: dict[str, Any],
) -> str:
    """Generate a compact (<4 KB) executive map so an Agent can orient in one read."""
    src = document["source"]
    meta = document.get("paper_metadata") or {}
    lines = [
        f"# Document Overview: {src['file_name']}",
        "",
        f"- **SHA-256:** `{src['sha256']}`",
        f"- **Backend:** `{src['backend']}` ({src.get('backend_version', 'unknown')}) | **Parser:** `{VERSION}`",
        f"- **Pages Parsed:** {len(document['pages'])} (physical pages {qc['pages_selected'][0]}–{qc['pages_selected'][-1]}) | **Extraction Status:** `{qc['status']}`",
        f"- **Layout Summary:** " + ", ".join(
            f"p.{p['page']}:{p.get('column_count_detected', 1)}col/{(p.get('page_quality') or {}).get('page_type', '?')}"
            for p in document["pages"][:20]
        ) + (" ..." if len(document["pages"]) > 20 else ""),
        "",
        "## Paper Metadata",
        f"- **Title:** {meta.get('title') or '<not detected>'} {meta.get('title_block_ids') or ''}",
        f"- **Authors:** {'; '.join(meta.get('authors') or []) or '<not detected>'}",
        f"- **Affiliations:** {'; '.join(meta.get('affiliations') or []) or '<not detected>'}",
        f"- **DOI / arXiv:** {meta.get('doi') or '—'} / {meta.get('arxiv_id') or '—'}",
        f"- **Keywords:** {', '.join(meta.get('keywords') or []) or '—'}",
    ]
    if meta.get("abstract"):
        snippet = meta["abstract"][:320] + ("..." if len(meta["abstract"]) > 320 else "")
        lines.append(f"- **Abstract ({meta.get('abstract_block_ids', [])}):** {snippet}")

    lines.extend(["", f"## Section Outline ({len(sections)} headings)"])
    if sections:
        for sec in sections[:40]:
            indent = "  " * (max(1, int(sec["level"])) - 1)
            lines.append(f"{indent}- [p.{sec['page']}|`{sec['source_block_id']}`] {sec['title']}")
        if len(sections) > 40:
            lines.append(f"- ... ({len(sections) - 40} more headings in `sections.json`)")
    else:
        lines.append("- None detected.")

    lines.extend(["", f"## Tables ({len(tables)} per-page, {len(logical_tables)} cross-page merged)"])
    for tbl in tables:
        cap = (tbl.get("caption") or "").replace("\n", " ")[:90]
        cont = f" [continues `{tbl['continuation_of']}`]" if tbl.get("continuation_of") else ""
        merged_flag = " [merged-cells]" if tbl.get("has_merged_cells") else ""
        lines.append(f"- `{tbl['id']}` (p.{tbl['page']}, {tbl['row_count']}×{tbl['column_count']}, `{tbl['engine']}`{merged_flag}{cont}): {cap or '<no caption>'}")

    display_eqs = [f for f in formulas if f.get("formula_type") == "display"]
    risky_eqs = [f for f in formulas if f.get("glyph_risk") not in ("clean", None)]
    lines.extend(["", f"## Formulas ({len(display_eqs)} display, {len(formulas) - len(display_eqs)} inline; {len(risky_eqs)} flagged glyph-risk)"])
    for eq in display_eqs[:20]:
        num = f"({eq['equation_number']})" if eq.get("equation_number") else "(unnumbered)"
        lines.append(f"- `{eq['id']}` p.{eq['page']} {num} [{eq.get('glyph_risk')}]: `{eq.get('latex_candidate', '')[:90]}`")
    if len(display_eqs) > 20:
        lines.append(f"- ... ({len(display_eqs) - 20} more in `formulas.md`)")

    captions = [f for f in figures if f.get("kind") == "caption"]
    visuals = [f for f in figures if f.get("kind") in ("embedded_image", "vector_figure_region")]
    lines.extend([
        "",
        f"## Figures, Captions & References",
        f"- **Visual Regions:** {len(visuals)} (raster + vector) | **Captions:** {len(captions)} | **Segmented References:** {len(references)}",
        "",
        f"## Quality Audit & Warnings ({len(qc['warnings'])})",
    ])
    if qc["warnings"]:
        for w in qc["warnings"][:25]:
            lines.append(f"- `{w.get('code')}` (p.{w.get('page', w.get('pages', 'all'))}): {w.get('message', '')}")
    else:
        lines.append("- No extraction warnings. Standard born-digital extraction completed cleanly.")
    lines.append("")
    return "\n".join(lines)


def make_manifest(output_directory: Path, source_sha256: str) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for name in (
        "overview.md",
        "structured_paper.json",
        "clean_paper.md",
        "document.json",
        "document.md",
        "tables.json",
        "tables.md",
        "formulas.json",
        "formulas.md",
        "figures.json",
        "sections.json",
        "references.json",
        "qc_report.json",
        "bbox.xhtml",
    ):
        path = output_directory / name
        if path.exists():
            files[name] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    return {"schema_version": SCHEMA_VERSION, "parser_version": VERSION, "source_sha256": source_sha256, "files": files}


def parse_pdf(arguments: argparse.Namespace) -> dict[str, Any]:
    pdf_path = Path(arguments.input).expanduser().resolve()
    if not pdf_path.is_file():
        raise ParseError(f"Input PDF does not exist or is not a file: {pdf_path}", 2)
    if pdf_path.suffix.lower() != ".pdf":
        raise ParseError("Input must have a .pdf extension; inspect mismatched files manually rather than guessing.", 2)
    output_directory = Path(arguments.output).expanduser().resolve()
    if output_directory.exists() and any(output_directory.iterdir()):
        raise ParseError("Use a fresh empty output directory; refusing to mix prior extraction artifacts with this run.", 2)
    output_directory.mkdir(parents=True, exist_ok=True)

    source_sha256 = sha256_file(pdf_path)
    fitz = import_pymupdf() if arguments.backend in ("auto", "pymupdf") else None
    warnings: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    page_rules: dict[int, list[dict[str, Any]]] = {}
    vector_figures_by_page: dict[int, list[dict[str, Any]]] = {}

    if arguments.backend == "pymupdf" and fitz is None:
        raise ParseError("PyMuPDF backend was requested but neither pymupdf nor fitz is installed.", 3)
    pdftotext = shutil.which("pdftotext")
    plumber_mod = import_pdfplumber() if (fitz is None and arguments.backend == "auto") else None

    if fitz is not None:
        pages, source, tables, page_rules, vector_figures_by_page, backend_warnings = extract_with_pymupdf(
            pdf_path, fitz, arguments.first_page, arguments.last_page, not arguments.no_tables
        )
        warnings.extend(backend_warnings)
    elif plumber_mod is not None:
        pages, source, tables, page_rules, backend_warnings = extract_with_pdfplumber_document(
            pdf_path, plumber_mod, arguments.first_page, arguments.last_page, not arguments.no_tables
        )
        warnings.extend(backend_warnings)
    elif arguments.backend in ("auto", "pdftotext") and pdftotext:
        pages, source, backend_warnings = extract_with_pdftotext(
            pdf_path, pdftotext, arguments.first_page, arguments.last_page, output_directory
        )
        warnings.extend(backend_warnings)
    elif arguments.backend == "pdftotext":
        raise ParseError("pdftotext backend was requested but the executable was not found on PATH.", 3)
    else:
        raise ParseError("No PDF text backend is available. Install PyMuPDF, pdfplumber, or provide Poppler pdftotext on PATH.", 3)

    source.update({"file_name": pdf_path.name, "sha256": source_sha256, "parser_version": VERSION})
    if arguments.last_page is not None and (not pages or pages[-1]["page"] < arguments.last_page):
        warnings.append({
            "code": "requested_page_range_truncated",
            "requested_last_page": arguments.last_page,
            "actual_last_page": pages[-1]["page"] if pages else None,
            "message": "Requested page range was not fully present; do not report full requested coverage.",
        })
    if source["backend"] == "pdftotext_bbox_layout":
        warnings.append({
            "code": "backend_structure_limits",
            "message": "Poppler word boxes do not provide embedded-image inventory, vector rules, font metrics, or original rotation flags; empty arrays do not establish absence.",
        })

    # Checkpoint raw extraction before OCR / heavy analysis
    write_json(
        output_directory / "extraction_checkpoint.json",
        {"schema_version": SCHEMA_VERSION, "status": "partial", "source": source, "pages": pages, "tables": tables, "warnings": warnings},
    )

    # Step 2: Classify page quality (scans, garbled CMap/PUA/CID) and apply OCR when needed
    low_text_pages: list[int] = []
    garbled_pages: list[int] = []
    ocr_candidates: list[int] = []
    for page in pages:
        q = classify_page_quality(page, ocr_threshold=arguments.ocr_threshold)
        if q["character_count"] < arguments.ocr_threshold:
            low_text_pages.append(int(page["page"]))
        if q["page_type"] == "garbled_font_encoding":
            garbled_pages.append(int(page["page"]))
        if q["ocr_recommended"]:
            ocr_candidates.append(int(page["page"]))

    if arguments.ocr == "always":
        ocr_candidates = [int(p["page"]) for p in pages]
    if arguments.ocr == "never":
        if ocr_candidates:
            for page in pages:
                if int(page["page"]) in ocr_candidates:
                    page["ocr_status"] = "disabled"
            warnings.append({"code": "ocr_disabled", "pages": ocr_candidates, "message": "Low-text, scanned, or garbled pages were not OCR processed."})
    else:
        warnings.extend(
            apply_ocr(
                pdf_path, pages, ocr_candidates, arguments.ocr_lang, arguments.dpi, fitz, output_directory, source.get("metadata")
            )
        )

    # Step 3: Baseline-aware superscript/subscript & Symbol-font rich_text reconstruction
    enrich_lines_with_rich_text(pages)

    # Step 4: Running headers/footers, page numbers, journal banners, rotated watermarks
    body_size = classify_running_and_margin_blocks(pages)

    # Step 5: Hybrid tables (pdfplumber fallback + borderless caption fallback + enrichment + cross-page linking)
    logical_tables: list[dict[str, Any]] = []
    if not arguments.no_tables:
        covered_pages = {int(t["page"]) for t in tables}
        fallback_pages = (
            [int(p["page"]) for p in pages]
            if not tables
            else sorted(set(table_caption_deficit_pages(pages, tables)) | (table_error_pages(warnings) - covered_pages))
        )
        plumber_tables, plumber_warnings = extract_with_pdfplumber(pdf_path, fallback_pages)
        warnings.extend(plumber_warnings)
        if plumber_tables:
            tables = reconcile_tables(tables, plumber_tables)

        # Borderless caption-anchored fallback for any remaining table-caption deficit pages
        deficit_after_plumber = set(table_caption_deficit_pages(pages, tables))
        borderless_new: list[dict[str, Any]] = []
        for page in pages:
            if int(page["page"]) in deficit_after_plumber:
                borderless_new.extend(extract_borderless_caption_tables(page, tables))
        if borderless_new:
            tables = reconcile_tables(tables, borderless_new)

        for tbl in tables:
            if "fallback_review_candidate" in tbl:
                warnings.append({
                    "code": "table_engine_disagreement",
                    "page": tbl["page"],
                    "table_id": tbl["id"],
                    "message": "Two engines disagree on one table region. Review both grids against the rendered page.",
                })

        warnings.extend(enrich_table_cells_and_annotations(tables, pages))
        logical_tables = link_cross_page_tables(tables)

    # Step 6: Footnotes, Page-1 Front-Matter Metadata, Column Gutters & Cross-Column Split, Captions & Headings
    footnotes = detect_footnotes(pages, body_size, page_rules)
    paper_metadata = extract_front_matter(pages, body_size)

    table_boxes_by_page: dict[int, list[list[float]]] = {}
    for tbl in tables:
        table_boxes_by_page.setdefault(int(tbl["page"]), []).append(tbl["bbox"])

    gutters_by_page: dict[int, list[float]] = {}
    for page in pages:
        pno = int(page["page"])
        t_boxes = table_boxes_by_page.get(pno, [])
        gutters = detect_column_gutters(page["blocks"], float(page["width"]), float(page["height"]), t_boxes)
        gutters_by_page[pno] = gutters
        if gutters:
            split_cross_column_blocks(page, gutters, t_boxes)
    # Re-enrich any split blocks with rich_text
    enrich_lines_with_rich_text(pages)

    figures = classify_captions_and_headings(pages, body_size, vector_figures_by_page)

    # Step 7: Spanning-Band + Column-Gutter Reading Order, Continuations, Section Paths & References
    for page in pages:
        pno = int(page["page"])
        order_page_blocks(page, gutters_by_page.get(pno, []), table_boxes_by_page.get(pno, []))

    continuations = link_paragraphs_and_continuations(pages)
    sections, references = build_sections_and_references(pages, paper_metadata)

    # Step 8: Display Formulas, Fractions & Equation Numbers
    formulas = extract_formulas(pages, page_rules, tables)
    warnings.extend(replacement_glyph_warnings(pages))

    caption_deficit = table_caption_deficit_pages(pages, tables)
    if caption_deficit and not arguments.no_tables:
        warnings.append({
            "code": "table_caption_without_structure",
            "pages": caption_deficit,
            "message": "Table captions were found on these pages but fewer structured tables were extracted. Use render_inspect.py to visually inspect and transcribe if required.",
        })

    # Step 8b: Independent self-check (heading number gaps, table slot conservation, PyMuPDF word recall)
    recommended_actions: list[str] = []
    top_sec_nums: list[int] = []
    for sec in sections:
        m_sn = re.match(r"^(\d+)(?:\.|\s|$)", str(sec.get("title") or "").strip())
        if m_sn and int(sec.get("level") or 1) == 1:
            num_v = int(m_sn.group(1))
            if 1 <= num_v <= 30 and num_v not in top_sec_nums:
                top_sec_nums.append(num_v)
    heading_gaps: list[int] = []
    if len(top_sec_nums) >= 2:
        for exp_n in range(min(top_sec_nums), max(top_sec_nums)):
            if exp_n not in top_sec_nums:
                heading_gaps.append(exp_n)
    if heading_gaps:
        warnings.append({
            "code": "heading_sequence_gap",
            "missing_numbers": heading_gaps,
            "message": f"Top-level numbered heading gap(s) detected: missing section(s) {heading_gaps}. Check document.md/overview.md for missed headings.",
        })
        recommended_actions.append(f"Inspect missing top-level section number(s) {heading_gaps} in document.md.")

    slot_mismatch_tables = [t["id"] for t in tables if not (t.get("grid_audit") or {}).get("slot_conservation_ok", True)]
    if slot_mismatch_tables:
        recommended_actions.append(f"Visually inspect table(s) with grid slot mismatch via render_inspect.py: {slot_mismatch_tables[:5]}")

    low_recall_pages: list[dict[str, Any]] = []
    if fitz is not None and source["backend"] == "pymupdf":
        try:
            with fitz.open(str(pdf_path)) as raw_doc:
                for page in pages:
                    if page.get("extraction") == "ocr":
                        continue
                    pno = int(page["page"])
                    if not (1 <= pno <= raw_doc.page_count):
                        continue
                    raw_toks = set(re.findall(r"[A-Za-z0-9]{3,}|[\u4e00-\u9fff]{2}", raw_doc[pno - 1].get_text("text") or ""))
                    if len(raw_toks) < 20:
                        continue
                    parsed_txt = " ".join(
                        str(ln.get("text") or "")
                        for blk in page.get("blocks", [])
                        if blk.get("type") == "text"
                        for ln in blk.get("lines", [])
                    )
                    parsed_toks = set(re.findall(r"[A-Za-z0-9]{3,}|[\u4e00-\u9fff]{2}", parsed_txt))
                    recall = round(len(raw_toks & parsed_toks) / max(1, len(raw_toks)), 4)
                    if recall < 0.90:
                        low_recall_pages.append({"page": pno, "word_recall": recall})
        except Exception:
            pass
    if low_recall_pages:
        warnings.append({
            "code": "low_word_recall",
            "pages": low_recall_pages,
            "message": f"Parsed text word recall < 90% on page(s) {[x['page'] for x in low_recall_pages]}; verify missing sidebars/footnotes via render_inspect.py.",
        })
        recommended_actions.append(f"Render and check low-recall page(s): {[x['page'] for x in low_recall_pages]}")
    if garbled_pages:
        recommended_actions.append(f"Garbled encoding on page(s) {garbled_pages}; verify OCR layer or run --ocr always.")
    if caption_deficit and not arguments.no_tables:
        recommended_actions.append(f"Table caption without extracted structure on page(s) {caption_deficit}; render crops and transcribe if needed.")

    self_check_verdict = "fail" if (not any(p.get("character_count", 0) for p in pages)) else ("warn" if (recommended_actions or warnings) else "pass")

    # Compute QC status
    partial_codes = {
        "ocr_unavailable", "ocr_language_unavailable", "ocr_failed", "ocr_disabled", "ocr_empty", "ocr_aborted_after_failures",
        "page_text_error", "table_caption_without_structure", "table_extraction_error", "pdfplumber_error",
        "table_cell_geometry_unresolved", "replacement_or_null_glyph", "image_extraction_error",
        "requested_page_range_truncated", "table_engine_disagreement", "ocr_native_layer_divergence",
    }
    status = "partial" if any(w.get("code") in partial_codes for w in warnings) else "success"
    if any(p.get("character_count", 0) == 0 for p in pages):
        status = "partial"
    if not any(p.get("character_count", 0) for p in pages):
        status = "partial"
        warnings.append({"code": "no_extracted_text", "message": "No text was recovered on any selected page; do not infer document content from its filename."})

    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "paper_metadata": paper_metadata,
        "pages": pages,
        "tables": [t["id"] for t in tables],
        "logical_tables": logical_tables,
        "continuations": continuations,
        "footnotes": footnotes,
        "reference_count": len(references),
    }

    qc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "status_meaning": "Extraction completeness indicator. Review warnings and flagged high-risk items before marking final task status.",
        "source_sha256": source_sha256,
        "pages_selected": [p["page"] for p in pages],
        "requested_page_range": {"first": arguments.first_page, "last": arguments.last_page},
        "backend_capabilities": {
            "embedded_image_inventory": source["backend"] == "pymupdf",
            "vector_rules_and_figures": source["backend"] == "pymupdf",
            "font_metrics": source["backend"] == "pymupdf",
            "booktabs_table_engine": source["backend"] == "pymupdf",
        },
        "page_types": {str(p["page"]): (p.get("page_quality") or {}).get("page_type", "unknown") for p in pages},
        "pages_with_text": [p["page"] for p in pages if p.get("character_count", 0) > 0],
        "low_text_pages": low_text_pages,
        "garbled_encoding_pages": garbled_pages,
        "ocr_candidate_pages": ocr_candidates,
        "ocr_attempted_pages": [p["page"] for p in pages if p.get("ocr_status") in ("attempted", "succeeded", "empty", "failed")],
        "ocr_succeeded_pages": [p["page"] for p in pages if p.get("ocr_status") == "succeeded"],
        "ocr_empty_pages": [p["page"] for p in pages if p.get("ocr_status") == "empty"],
        "ocr_failed_pages": [p["page"] for p in pages if p.get("ocr_status") == "failed"],
        "ocr_unattempted_pages": [p["page"] for p in pages if p.get("ocr_status") in ("candidate", "unavailable", "language_unavailable", "disabled", "skipped_after_repeated_failures")],
        "ocr_pages": [p["page"] for p in pages if p.get("extraction") == "ocr"],
        "empty_or_unreadable_pages": [p["page"] for p in pages if p.get("character_count", 0) == 0],
        "table_count": len(tables),
        "logical_cross_page_table_count": len(logical_tables),
        "formula_count": len(formulas),
        "formula_candidate_count": len(formulas),
        "high_risk_formula_count": sum(1 for f in formulas if f.get("glyph_risk") not in ("clean", None)),
        "figure_and_caption_record_count": len(figures),
        "footnote_count": len(footnotes),
        "section_candidate_count": len(sections),
        "reference_count": len(references),
        "continuation_link_count": len(continuations),
        "warnings": warnings,
        "self_check": {
            "verdict": self_check_verdict,
            "heading_sequence_gaps": heading_gaps,
            "table_slot_mismatch_ids": slot_mismatch_tables,
            "low_word_recall_pages": low_recall_pages,
            "recommended_actions": recommended_actions,
        },
        "targeted_visual_review_targets": [
            *[f"table:{t['id']}" for t in tables if t.get("has_merged_cells") or "fallback_review_candidate" in t or t.get("engine") == "borderless_spatial_fallback" or t["id"] in slot_mismatch_tables],
            *[f"formula:{f['id']}" for f in formulas if f.get("glyph_risk") not in ("clean", None)],
            *[f"page:{p['page']}" for p in pages if p.get("extraction") == "ocr" or (p.get("page_quality") or {}).get("page_type") in ("scanned_no_text", "garbled_font_encoding")],
        ],
    }

    # Write all outputs
    structured_paper = build_structured_paper(
        document, sections, tables, logical_tables, formulas, figures, references, qc
    )
    qc["paragraphs_count"] = structured_paper["structure_coverage"]["paragraphs_count"]
    write_json(output_directory / "document.json", document)
    (output_directory / "document.md").write_text(document_markdown(document, tables), encoding="utf-8")
    write_json(output_directory / "structured_paper.json", structured_paper)
    (output_directory / "clean_paper.md").write_text(render_clean_paper_markdown(structured_paper), encoding="utf-8")
    (output_directory / "overview.md").write_text(
        overview_markdown(document, sections, tables, logical_tables, formulas, figures, references, qc),
        encoding="utf-8",
    )
    write_json(output_directory / "tables.json", tables)
    (output_directory / "tables.md").write_text(tables_markdown(tables, logical_tables), encoding="utf-8")
    write_json(output_directory / "formulas.json", formulas)
    (output_directory / "formulas.md").write_text(formulas_markdown(formulas), encoding="utf-8")
    write_json(output_directory / "figures.json", figures)
    write_json(output_directory / "sections.json", sections)
    write_json(output_directory / "references.json", references)
    write_json(output_directory / "qc_report.json", qc)
    write_json(output_directory / "manifest.json", make_manifest(output_directory, source_sha256))

    return {
        "status": status,
        "parser_version": VERSION,
        "output_directory": str(output_directory),
        "source_sha256": source_sha256,
        "backend": source["backend"],
        "pages": len(pages),
        "sections": len(sections),
        "paragraphs": structured_paper["structure_coverage"]["paragraphs_count"],
        "tables": len(tables),
        "logical_tables": len(logical_tables),
        "formulas": len(formulas),
        "references": len(references),
        "warnings": len(warnings),
        "self_check_verdict": self_check_verdict,
        "recommended_actions": recommended_actions,
        "targeted_review_count": len(qc["targeted_visual_review_targets"]),
    }


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Path to the source PDF")
    parser.add_argument("--output", required=True, help="Fresh empty directory for structured extraction artifacts")
    parser.add_argument("--backend", choices=("auto", "pymupdf", "pdftotext"), default="auto")
    parser.add_argument("--first-page", type=int, default=1, help="One-based first PDF page (default: 1)")
    parser.add_argument("--last-page", type=int, default=None, help="One-based inclusive last PDF page")
    parser.add_argument("--ocr", choices=("auto", "always", "never"), default="auto")
    parser.add_argument("--ocr-lang", default="auto", help="Tesseract language expression, e.g. auto, eng, or chi_sim+eng")
    parser.add_argument("--ocr-threshold", type=int, default=25, help="Attempt OCR below this many non-whitespace characters per page")
    parser.add_argument("--dpi", type=int, default=300, help="Rasterization resolution for OCR (default: 300)")
    parser.add_argument("--no-tables", action="store_true", help="Skip structural table detection")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_argument_parser()
    arguments = parser.parse_args(argv)
    if arguments.first_page < 1 or (arguments.last_page is not None and arguments.last_page < arguments.first_page):
        parser.error("Require 1 <= first-page <= last-page.")
    if arguments.dpi < 72 or arguments.dpi > 600:
        parser.error("OCR DPI must be between 72 and 600.")
    if arguments.ocr_threshold < 0:
        parser.error("OCR threshold must be nonnegative.")
    try:
        summary = parse_pdf(arguments)
    except ParseError as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return exc.code
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": f"Unexpected parser failure: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 5
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
