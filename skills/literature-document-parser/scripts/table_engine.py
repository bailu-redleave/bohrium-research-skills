#!/usr/bin/env python3
"""Hybrid scientific table engine: PyMuPDF + Booktabs three-line vector rules + pdfplumber + borderless fallback.

Handles multi-level headers (cmidrule/colspan), rowspan candidates, table captions & footnotes,
cross-page continuations, cell-level source_line_ids provenance, Markdown and HTML exports.
"""

from __future__ import annotations

import html as html_lib
import re
import statistics
from pathlib import Path
from typing import Any, Sequence

from formula_engine import format_line_rich_text
from pdf_utils import (
    bbox_round,
    bbox_union,
    box_area,
    box_center,
    box_containment,
    box_intersection_area,
    box_iou,
    join_positioned_words,
    point_in_box,
    suppress_stdout,
    transformed_bbox,
)

TABLE_CAPTION_RE = re.compile(
    r"^\s*(?:extended\s+data\s+|supplementary\s+)?(?:table|tab\.|表|附表|续表)\s*([S]?\d+(?:[.-]\d+)*[a-z]?)",
    re.I,
)
CONTINUATION_RE = re.compile(r"(?:continued|cont\.|cont['’]d|续表|（续）|\(续\)|续\s*$)", re.I)
TABLE_FOOTNOTE_RE = re.compile(r"^\s*(?:[*†‡§¶]|[a-f]\s+[A-Z\u4e00-\u9fff]|Note[s]?[:.]|注[:：]|Abbreviations?[:.])")


def extract_page_rules(page: Any, fitz: Any, rotation_matrix: Any) -> list[dict[str, Any]]:
    """Extract horizontal and vertical vector rules from PyMuPDF page drawings."""
    rules: list[dict[str, Any]] = []
    try:
        drawings = page.get_drawings()
    except Exception:
        return rules

    for d in drawings:
        # Process individual items (lines and thin filled rectangles)
        items = d.get("items") or []
        stroke_w = float(d.get("width") or 0.5)
        for item in items:
            op = item[0]
            if op == "l" and len(item) >= 3:
                p1, p2 = item[1], item[2]
                x0, x1 = min(float(p1.x), float(p2.x)), max(float(p1.x), float(p2.x))
                y0, y1 = min(float(p1.y), float(p2.y)), max(float(p1.y), float(p2.y))
                pad = max(0.3, stroke_w / 2.0)
                rect = transformed_bbox(fitz, rotation_matrix, [x0, y0 - pad if abs(y1 - y0) < 2 else y0, x1, y1 + pad if abs(y1 - y0) < 2 else y1])
                rw, rh = rect[2] - rect[0], rect[3] - rect[1]
                if rw >= 6.0 and rh <= 4.0:
                    rules.append({"orientation": "horizontal", "bbox": rect, "width": round(rw, 3), "y": round((rect[1] + rect[3]) / 2.0, 3)})
                elif rh >= 6.0 and rw <= 4.0:
                    rules.append({"orientation": "vertical", "bbox": rect, "height": round(rh, 3), "x": round((rect[0] + rect[2]) / 2.0, 3)})
            elif op == "re" and len(item) >= 2:
                r = item[1]
                rect = transformed_bbox(fitz, rotation_matrix, [float(r.x0), float(r.y0), float(r.x1), float(r.y1)])
                rw, rh = rect[2] - rect[0], rect[3] - rect[1]
                if rw >= 6.0 and rh <= 4.0:
                    rules.append({"orientation": "horizontal", "bbox": rect, "width": round(rw, 3), "y": round((rect[1] + rect[3]) / 2.0, 3)})
                elif rh >= 6.0 and rw <= 4.0:
                    rules.append({"orientation": "vertical", "bbox": rect, "height": round(rh, 3), "x": round((rect[0] + rect[2]) / 2.0, 3)})
                elif rw >= 120.0 and 8.0 <= rh <= 38.0:
                    # Shaded table header or alternating zebra-row band (non-white fill, common in Nature/Science/Elsevier)
                    fill = d.get("fill")
                    if fill and any(float(c) < 0.98 for c in fill):
                        top_edge = bbox_round([rect[0], rect[1], rect[2], rect[1] + 0.5])
                        bot_edge = bbox_round([rect[0], rect[3] - 0.5, rect[2], rect[3]])
                        rules.append({"orientation": "horizontal", "bbox": top_edge, "width": round(rw, 3), "y": round(rect[1], 3), "from_shading": True})
                        rules.append({"orientation": "horizontal", "bbox": bot_edge, "width": round(rw, 3), "y": round(rect[3], 3), "from_shading": True})
    return _deduplicate_rules(rules)


def _deduplicate_rules(rules: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge duplicate or collinear touching horizontal/vertical rules."""
    h_rules = sorted([r for r in rules if r["orientation"] == "horizontal"], key=lambda r: (r["y"], r["bbox"][0]))
    v_rules = sorted([r for r in rules if r["orientation"] == "vertical"], key=lambda r: (r["x"], r["bbox"][1]))
    merged_h: list[dict[str, Any]] = []
    for r in h_rules:
        if merged_h and abs(r["y"] - merged_h[-1]["y"]) <= 1.8 and r["bbox"][0] <= merged_h[-1]["bbox"][2] + 3.0:
            nb = bbox_union([merged_h[-1]["bbox"], r["bbox"]])
            merged_h[-1] = {"orientation": "horizontal", "bbox": nb, "width": round(nb[2] - nb[0], 3), "y": round((nb[1] + nb[3]) / 2.0, 3)}
        else:
            merged_h.append(dict(r))
    merged_v: list[dict[str, Any]] = []
    for r in v_rules:
        if merged_v and abs(r["x"] - merged_v[-1]["x"]) <= 1.8 and r["bbox"][1] <= merged_v[-1]["bbox"][3] + 3.0:
            nb = bbox_union([merged_v[-1]["bbox"], r["bbox"]])
            merged_v[-1] = {"orientation": "vertical", "bbox": nb, "height": round(nb[3] - nb[1], 3), "x": round((nb[0] + nb[2]) / 2.0, 3)}
        else:
            merged_v.append(dict(r))
    return merged_h + merged_v


def _collect_table_spans(page_record: dict[str, Any], region: Sequence[float]) -> list[dict[str, Any]]:
    """Collect text spans (with their parent line_id and rich formatting) inside a table bbox."""
    items: list[dict[str, Any]] = []
    rx0, ry0, rx1, ry1 = [float(v) for v in region]
    for block in page_record.get("blocks", []):
        if block.get("type") != "text":
            continue
        for line in block.get("lines", []):
            spans = line.get("spans") or []
            if spans:
                for sp in spans:
                    txt = str(sp.get("text", ""))
                    if not txt.strip():
                        continue
                    cx, cy = box_center(sp["bbox"])
                    if rx0 - 4.0 <= cx <= rx1 + 4.0 and ry0 - 2.0 <= cy <= ry1 + 2.0:
                        items.append({
                            "text": txt,
                            "bbox": sp["bbox"],
                            "size": sp.get("size"),
                            "origin": sp.get("origin"),
                            "flags": sp.get("flags", 0),
                            "superscript_flag": sp.get("superscript_flag", False),
                            "font": sp.get("font"),
                            "line_id": line["id"],
                        })
            else:
                txt = str(line.get("text", ""))
                if not txt.strip():
                    continue
                cx, cy = box_center(line["bbox"])
                if rx0 - 4.0 <= cx <= rx1 + 4.0 and ry0 - 2.0 <= cy <= ry1 + 2.0:
                    items.append({
                        "text": txt,
                        "bbox": line["bbox"],
                        "size": None,
                        "origin": None,
                        "flags": 0,
                        "superscript_flag": False,
                        "font": None,
                        "line_id": line["id"],
                    })
    return items


def _cluster_spans_into_rows(spans: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group spans into visual rows by vertical overlap / center distance."""
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: (box_center(s["bbox"])[1], float(s["bbox"][0])))
    rows: list[list[dict[str, Any]]] = []
    row_y_ranges: list[list[float]] = []  # [y0, y1]
    for sp in ordered:
        sy0, sy1 = float(sp["bbox"][1]), float(sp["bbox"][3])
        sh = max(2.0, sy1 - sy0)
        scy = (sy0 + sy1) / 2.0
        placed = False
        for idx in range(len(rows) - 1, max(-1, len(rows) - 4), -1):
            ry0, ry1 = row_y_ranges[idx]
            rh = max(2.0, ry1 - ry0)
            rcy = (ry0 + ry1) / 2.0
            y_ov = min(sy1, ry1) - max(sy0, ry0)
            if y_ov >= 0.25 * min(sh, rh) or abs(scy - rcy) <= max(4.5, 0.50 * max(sh, rh)):
                rows[idx].append(sp)
                row_y_ranges[idx] = [min(ry0, sy0), max(ry1, sy1)]
                placed = True
                break
        if not placed:
            rows.append([sp])
            row_y_ranges.append([sy0, sy1])
    for row in rows:
        row.sort(key=lambda s: float(s["bbox"][0]))
    return rows


def _cluster_row_tokens(row_spans: Sequence[dict[str, Any]], gap_factor: float = 0.85) -> list[dict[str, Any]]:
    """Group horizontally adjacent spans within a single row into cell-level text chunks."""
    if not row_spans:
        return []
    chunks: list[list[dict[str, Any]]] = [[row_spans[0]]]
    for sp in row_spans[1:]:
        prev = chunks[-1][-1]
        gap = float(sp["bbox"][0]) - float(prev["bbox"][2])
        h = max(4.0, float(prev.get("size") or (prev["bbox"][3] - prev["bbox"][1])))
        # A gap larger than ~0.85*font_size (at least 7pt) likely separates columns
        if gap > max(7.0, h * gap_factor):
            chunks.append([sp])
        else:
            chunks[-1].append(sp)
    result: list[dict[str, Any]] = []
    for grp in chunks:
        raw_txt = join_positioned_words(grp).strip()
        rich_info = format_line_rich_text({"text": raw_txt, "spans": grp})
        result.append({
            "text": rich_info["rich_text"] if rich_info["has_scripts"] or rich_info["glyph_risk"] == "symbol_font_decoded" else raw_txt,
            "raw_text": raw_txt,
            "bbox": bbox_union([s["bbox"] for s in grp]),
            "line_ids": list(dict.fromkeys(s["line_id"] for s in grp)),
        })
    return result


def _infer_column_intervals(
    body_rows_chunks: Sequence[Sequence[dict[str, Any]]],
    x_left: float,
    x_right: float,
) -> list[tuple[float, float]]:
    """Infer column [x0, x1] intervals from body-row chunk x-projections (immune to spanning headers)."""
    all_chunks = [c for row in body_rows_chunks for c in row]
    if not all_chunks:
        return []
    intervals = sorted((float(c["bbox"][0]), float(c["bbox"][2])) for c in all_chunks)
    merged: list[list[float]] = [[intervals[0][0], intervals[0][1]]]
    for s, e in intervals[1:]:
        # Merge overlapping or nearly touching x-intervals (< 5 pt gap)
        if s <= merged[-1][1] + 5.0:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])

    # Convert merged column ink bands into contiguous column slot boundaries
    if len(merged) < 2:
        return [(merged[0][0], merged[0][1])]
    slots: list[tuple[float, float]] = []
    for i, (s, e) in enumerate(merged):
        lo = x_left if i == 0 else (merged[i - 1][1] + s) / 2.0
        hi = x_right if i == len(merged) - 1 else (e + merged[i + 1][0]) / 2.0
        slots.append((round(lo, 2), round(hi, 2)))
    return slots


def _build_grid_from_rows(
    header_rows_chunks: Sequence[Sequence[dict[str, Any]]],
    body_rows_chunks: Sequence[Sequence[dict[str, Any]]],
    col_slots: Sequence[tuple[float, float]],
    cmidrules: Sequence[dict[str, Any]],
) -> tuple[list[list[str | None]], list[dict[str, Any]], list[str]]:
    """Map header and body chunks into a 2D grid + rich cell_objects with colspan/rowspan."""
    ncols = len(col_slots)
    all_rows_chunks = [(True, r) for r in header_rows_chunks] + [(False, r) for r in body_rows_chunks]
    grid: list[list[str | None]] = []
    cell_objects: list[dict[str, Any]] = []
    all_line_ids: list[str] = []

    def span_columns(box: Sequence[float], is_header: bool) -> tuple[int, int]:
        cx0, cx1 = float(box[0]), float(box[2])
        # Check if a cmidrule directly beneath this header chunk defines its exact column span!
        if is_header and cmidrules:
            by1 = float(box[3])
            for cm in cmidrules:
                if 0.0 <= float(cm["y"]) - by1 <= 12.0:
                    mx0, mx1 = float(cm["bbox"][0]), float(cm["bbox"][2])
                    # Chunk center sits inside cmidrule
                    if mx0 - 4.0 <= (cx0 + cx1) / 2.0 <= mx1 + 4.0:
                        cols = [i for i, (s, e) in enumerate(col_slots) if min(mx1, e) - max(mx0, s) > 0.25 * (e - s)]
                        if len(cols) >= 2:
                            return cols[0], cols[-1]
        # Otherwise check overlap with column slots
        overlapping = [i for i, (s, e) in enumerate(col_slots) if min(cx1, e) - max(cx0, s) > 2.0]
        if not overlapping:
            mid = (cx0 + cx1) / 2.0
            best = min(range(ncols), key=lambda i: abs((col_slots[i][0] + col_slots[i][1]) / 2.0 - mid))
            return best, best
        if is_header and len(overlapping) >= 2:
            # Verify genuine multi-column coverage (not just 2pt overhang)
            significant = [i for i in overlapping if min(cx1, col_slots[i][1]) - max(cx0, col_slots[i][0]) >= 6.0]
            if len(significant) >= 2:
                return significant[0], significant[-1]
        # Single-column assignment by max overlap
        best = max(overlapping, key=lambda i: min(cx1, col_slots[i][1]) - max(cx0, col_slots[i][0]))
        return best, best

    for r_idx, (is_hdr, chunks) in enumerate(all_rows_chunks):
        row_vals: list[str | None] = [None] * ncols
        row_raw: list[str | None] = [None] * ncols
        row_boxes: list[list[float] | None] = [None] * ncols
        row_lids: list[list[str]] = [[] for _ in range(ncols)]
        row_colspans: list[int] = [1] * ncols
        covered_by_span: set[int] = set()

        for ch in chunks:
            c0, c1 = span_columns(ch["bbox"], is_hdr)
            colspan = c1 - c0 + 1
            if row_vals[c0] is None:
                row_vals[c0] = ch["text"]
                row_raw[c0] = ch["raw_text"]
                row_boxes[c0] = ch["bbox"]
                row_lids[c0] = list(ch["line_ids"])
                row_colspans[c0] = colspan
                for cc in range(c0 + 1, c1 + 1):
                    covered_by_span.add(cc)
                    row_colspans[cc] = 0  # continuation of spanning cell
            else:
                # Append to same cell if multiple fragments landed in the same slot
                row_vals[c0] = f"{row_vals[c0]} {ch['text']}".strip()
                row_raw[c0] = f"{row_raw[c0]} {ch['raw_text']}".strip()
                row_boxes[c0] = bbox_union([row_boxes[c0], ch["bbox"]]) if row_boxes[c0] else ch["bbox"]
                row_lids[c0] = list(dict.fromkeys(row_lids[c0] + ch["line_ids"]))
            for lid in ch["line_ids"]:
                if lid not in all_line_ids:
                    all_line_ids.append(lid)

        grid.append(row_vals)
        for c_idx in range(ncols):
            cell_objects.append({
                "row": r_idx + 1,
                "column": c_idx + 1,
                "rowspan": 1,
                "colspan": row_colspans[c_idx],
                "is_header": is_hdr,
                "value": row_vals[c_idx],
                "raw_value": row_raw[c_idx],
                "is_null": row_vals[c_idx] is None,
                "spanned_continuation": c_idx in covered_by_span,
                "bbox": row_boxes[c_idx],
                "source_line_ids": row_lids[c_idx],
                "geometry_status": "rule_and_span_inferred" if row_boxes[c_idx] else "empty_slot",
            })

    # Detect rowspan_candidates in body rows (leading column non-null followed by null in same group)
    hdr_count = len(header_rows_chunks)
    if len(grid) > hdr_count + 1 and ncols >= 2:
        last_group_val: str | None = None
        for r_idx in range(hdr_count, len(grid)):
            first_val = grid[r_idx][0]
            other_non_null = any(v is not None for v in grid[r_idx][1:])
            if first_val is not None:
                last_group_val = first_val
            elif other_non_null and last_group_val is not None:
                cell = cell_objects[r_idx * ncols]
                cell["rowspan_candidate"] = True
                cell["interpreted_group_value"] = last_group_val

    return grid, cell_objects, all_line_ids


def _flatten_column_headers(grid: Sequence[Sequence[str | None]], cell_objects: Sequence[dict[str, Any]], header_row_count: int) -> list[str]:
    if not grid or header_row_count <= 0:
        return []
    ncols = max((len(r) for r in grid), default=0)
    if ncols == 0:
        return []
    # Map each (r, c) to effective header label accounting for colspan
    col_parts: list[list[str]] = [[] for _ in range(ncols)]
    for r in range(min(header_row_count, len(grid))):
        row_cells = [c for c in cell_objects if c["row"] == r + 1]
        for cell in row_cells:
            val = cell.get("value")
            cs = int(cell.get("colspan", 1))
            if val and cs >= 1:
                c0 = cell["column"] - 1
                for cc in range(c0, min(ncols, c0 + cs)):
                    if not col_parts[cc] or col_parts[cc][-1] != val:
                        col_parts[cc].append(val)
    return [" / ".join(parts) if parts else f"Column {i + 1}" for i, parts in enumerate(col_parts)]


def render_table_html(table: dict[str, Any]) -> str:
    """Render structured table with colspan/rowspan and thead/tbody as clean HTML."""
    rows = table.get("rows") or []
    ncols = int(table.get("column_count") or max((len(r) for r in rows), default=0))
    if not rows or ncols == 0:
        return ""
    hdr_count = int(table.get("header_row_count") or 0)
    cell_map = {(c["row"], c["column"]): c for c in table.get("cell_objects") or []}

    parts = ["<table>"]
    if table.get("caption"):
        parts.append(f"  <caption>{html_lib.escape(str(table['caption']))}</caption>")

    def emit_row(r_idx: int, tag: str) -> str:
        tds = []
        for c_idx in range(ncols):
            cell = cell_map.get((r_idx + 1, c_idx + 1))
            if cell and (cell.get("spanned_continuation") or int(cell.get("colspan", 1)) == 0):
                continue
            val = cell["value"] if cell else (rows[r_idx][c_idx] if c_idx < len(rows[r_idx]) else None)
            cs = int(cell.get("colspan", 1)) if cell else 1
            rs = int(cell.get("rowspan", 1)) if cell else 1
            attrs = ""
            if cs > 1:
                attrs += f' colspan="{cs}"'
            if rs > 1:
                attrs += f' rowspan="{rs}"'
            text = "" if val is None else html_lib.escape(str(val)).replace("\n", "<br>")
            tds.append(f"<{tag}{attrs}>{text}</{tag}>")
        return "    <tr>" + "".join(tds) + "</tr>"

    if hdr_count > 0:
        parts.append("  <thead>")
        for r in range(min(hdr_count, len(rows))):
            parts.append(emit_row(r, "th"))
        parts.append("  </thead>")
    parts.append("  <tbody>")
    for r in range(hdr_count, len(rows)):
        parts.append(emit_row(r, "td"))
    parts.append("  </tbody>")
    parts.append("</table>")
    return "\n".join(parts)


def _has_adjacent_table_caption(page_record: dict[str, Any], x_left: float, x_right: float, y_top: float, y_bottom: float) -> bool:
    for blk in page_record.get("blocks", []):
        if blk.get("type") != "text":
            continue
        txt = blk.get("text", "").strip()
        if not TABLE_CAPTION_RE.match(txt):
            continue
        bx0, by0, bx1, by1 = [float(v) for v in blk["bbox"]]
        if min(x_right, bx1) - max(x_left, bx0) <= 0:
            continue
        if (-6.0 <= y_top - by1 <= 65.0) or (-6.0 <= by0 - y_bottom <= 50.0):
            return True
    return False


_INTERVENING_BREAK_RE = re.compile(
    r"^\s*(?:(?:fig(?:ure)?\.?\s*[S]?\d+|table\s*[S]?\d+|tab\.\s*[S]?\d+|图\s*\d+|表\s*\d+)\b|"
    r"(?:abstract|introduction|related\s+work|background|discussion|conclusions?|references|bibliography|acknowledg(?:e)?ments?|摘要|引言|参考文献)\s*$|"
    r"[一二三四五六七八九十]+、|"
    r"[IVX]{1,4}\.\s+[A-Z]|"
    r"\d+(?:\.\d+)*\.\s+[A-Z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff\s-]{2,60}$)",
    re.I,
)


def extract_booktabs_tables(
    page_record: dict[str, Any],
    rules: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect scientific three-line (booktabs) and horizontal-ruled tables from vector rules + spans.

    Includes strict anti-false-positive guards against running header/footer rules, abstract boxes,
    algorithm boxes, and two-column prose between horizontal page dividers.
    """
    page_width = max(1.0, float(page_record.get("width") or 600.0))
    page_height = max(1.0, float(page_record.get("height") or 800.0))
    pno = int(page_record["page"])
    h_rules = sorted([r for r in rules if r.get("orientation") == "horizontal"], key=lambda r: r["y"])
    # Exclude running header/footer margin rules (<8.5% or >91.5% page height) so they NEVER swallow page body!
    major_rules = [
        r for r in h_rules
        if r["width"] >= page_width * 0.24
        and page_height * 0.085 <= float(r["y"]) <= page_height * 0.915
    ]
    if len(major_rules) < 2:
        return []

    # Group horizontally aligned major rules (similar x0 and x1 within 22pt), breaking on captions or section headings
    groups: list[list[dict[str, Any]]] = []
    used = [False] * len(major_rules)
    for i, r in enumerate(major_rules):
        if used[i]:
            continue
        grp = [r]
        used[i] = True
        rx0, rx1 = r["bbox"][0], r["bbox"][2]
        for j in range(i + 1, len(major_rules)):
            if used[j]:
                continue
            cand = major_rules[j]
            cx0, cx1 = cand["bbox"][0], cand["bbox"][2]
            if abs(cx0 - rx0) <= 22.0 and abs(cx1 - rx1) <= 22.0 and (cand["y"] - grp[-1]["y"]) <= 420.0:
                has_breaker = False
                for blk in page_record.get("blocks", []):
                    if blk.get("type") != "text":
                        continue
                    bx0, by0, bx1, by1 = [float(v) for v in blk["bbox"]]
                    by = (by0 + by1) / 2.0
                    if grp[-1]["y"] + 2.0 < by < cand["y"] - 2.0 and min(rx1, bx1) - max(rx0, bx0) > 10.0:
                        first_ln = blk.get("text", "").strip().splitlines()[0].strip() if blk.get("text", "").strip() else ""
                        if _INTERVENING_BREAK_RE.match(first_ln):
                            has_breaker = True
                            break
                if has_breaker:
                    break
                grp.append(cand)
                used[j] = True
        # Trim unrelated leading divider rules sitting >95pt above the actual top+mid header band
        while len(grp) >= 3 and (grp[1]["y"] - grp[0]["y"]) > 95.0:
            grp = grp[1:]
        if len(grp) >= 2:
            groups.append(grp)

    tables: list[dict[str, Any]] = []
    for grp in groups:
        top_rule = grp[0]
        bottom_rule = grp[-1]
        y_top, y_bottom = top_rule["y"], bottom_rule["y"]
        if y_bottom - y_top < 20.0:
            continue
        x_left = min(r["bbox"][0] for r in grp)
        x_right = max(r["bbox"][2] for r in grp)
        region = [x_left, y_top, x_right, y_bottom]

        inner_major = [r for r in grp[1:-1] if y_top + 6.0 < r["y"] < y_bottom - 6.0]
        has_table_cap = _has_adjacent_table_caption(page_record, x_left, x_right, y_top, y_bottom)
        # 2-rule group (no mid-rule) is ONLY accepted when explicitly anchored by a Table/表 caption!
        if not inner_major and not has_table_cap:
            continue
        # For 3+ rule groups, header band (top -> first midrule) must be compact (<= 95pt)
        if inner_major and (inner_major[0]["y"] - y_top) > 95.0 and not has_table_cap:
            continue

        spans = _collect_table_spans(page_record, region)
        if len(spans) < 4:
            continue

        cmidrules = [
            r for r in h_rules
            if y_top + 4.0 < r["y"] < y_bottom - 4.0
            and r["bbox"][0] >= x_left - 4.0
            and r["bbox"][2] <= x_right + 4.0
            and r["width"] < (x_right - x_left) * 0.85
            and r["width"] >= 18.0
        ]

        # Midrule separating header from body is typically the first inner major rule
        mid_y = inner_major[0]["y"] if inner_major else None

        all_rows = _cluster_spans_into_rows(spans)
        if len(all_rows) < 2:
            continue

        # Guard against ruled Algorithm boxes (e.g., LaTeX algorithm2e top/mid/bottom rules)
        first_row_text = " ".join(str(s.get("text", "")).strip() for s in all_rows[0]).strip()
        if re.match(r"^\s*(?:algorithm|算法)\s*\d+", first_row_text, re.I):
            continue

        if mid_y is not None:
            header_rows = [r for r in all_rows if statistics.median(box_center(s["bbox"])[1] for s in r) < mid_y]
            body_rows = [r for r in all_rows if statistics.median(box_center(s["bbox"])[1] for s in r) >= mid_y]
        else:
            # 2-rule table (top & bottom only, caption-anchored): treat first row as header candidate
            header_rows = all_rows[:1]
            body_rows = all_rows[1:]

        if not body_rows:
            body_rows = all_rows[1:]
            header_rows = all_rows[:1]

        header_chunks = [_cluster_row_tokens(r) for r in header_rows]
        body_chunks = [_cluster_row_tokens(r) for r in body_rows]

        # Merge wrapped single-column continuation sub-rows inside body rows (e.g., long wrapped model/method name
        # on 2 tight lines where all other columns are empty), without touching rowspan rows where col 0 is empty.
        if len(body_chunks) >= 2:
            row_ys = [statistics.median(box_center(c["bbox"])[1] for c in rc) for rc in body_chunks if rc]
            row_gaps = [row_ys[k + 1] - row_ys[k] for k in range(len(row_ys) - 1) if row_ys[k + 1] > row_ys[k]]
            med_gap = statistics.median(row_gaps) if row_gaps else 16.0
            merged_body: list[list[dict[str, Any]]] = [body_chunks[0]]
            for rc in body_chunks[1:]:
                prev_rc = merged_body[-1]
                if len(rc) == 1 and len(prev_rc) >= 2:
                    cur_y0 = float(rc[0]["bbox"][1])
                    prev_y1 = max(float(c["bbox"][3]) for c in prev_rc)
                    if cur_y0 - prev_y1 <= max(5.5, med_gap * 0.40):
                        cx0, cx1 = float(rc[0]["bbox"][0]), float(rc[0]["bbox"][2])
                        aligned = [
                            c for c in prev_rc
                            if min(cx1, float(c["bbox"][2])) - max(cx0, float(c["bbox"][0])) > 0
                            or abs(cx0 - float(c["bbox"][0])) <= 12.0
                        ]
                        if aligned:
                            target_c = min(aligned, key=lambda c: abs(cx0 - float(c["bbox"][0])))
                            target_c["text"] = f"{target_c['text']} {rc[0]['text']}".strip()
                            target_c["raw_text"] = f"{target_c['raw_text']} {rc[0]['raw_text']}".strip()
                            target_c["bbox"] = bbox_union([target_c["bbox"], rc[0]["bbox"]])
                            target_c["line_ids"] = list(dict.fromkeys(target_c["line_ids"] + rc[0]["line_ids"]))
                            continue
                merged_body.append(rc)
            body_chunks = merged_body

        # Infer columns primarily from body rows (immune to multi-column spanning headers!)
        col_slots = _infer_column_intervals(body_chunks, x_left, x_right)
        if len(col_slots) < 2:
            # Retry including header rows if body had only 1 detected interval
            col_slots = _infer_column_intervals(header_chunks + body_chunks, x_left, x_right)
        if len(col_slots) < 2:
            continue

        grid, cell_objects, line_ids = _build_grid_from_rows(header_chunks, body_chunks, col_slots, cmidrules)
        ncols = len(col_slots)
        hdr_count = len(header_chunks)

        # Prose-vs-table anti-false-positive gate for uncaptioned 2-column regions
        if not has_table_cap and ncols == 2:
            body_vals = [str(v).strip() for row in grid[hdr_count:] for v in row if v is not None and str(v).strip()]
            if body_vals:
                med_words = statistics.median(len(v.split()) for v in body_vals)
                num_ratio = sum(1 for v in body_vals if re.search(r"\d", v)) / len(body_vals)
                if med_words >= 4.5 and num_ratio < 0.25:
                    continue

        col_headers = _flatten_column_headers(grid, cell_objects, hdr_count)
        has_merged_headers = any(int(c.get("colspan", 1)) > 1 for c in cell_objects)

        table_obj: dict[str, Any] = {
            "id": f"p{pno:04d}_t{len(tables) + 1:02d}",
            "page": pno,
            "bbox": bbox_round(region),
            "coordinate_space": "displayed_page_top_left",
            "engine": "booktabs_vector_rules",
            "row_count": len(grid),
            "column_count": ncols,
            "header_row_count": hdr_count,
            "column_headers": col_headers,
            "has_merged_cells": has_merged_headers or any(c.get("rowspan_candidate") for c in cell_objects),
            "rows": grid,
            "cell_objects": cell_objects,
            "cell_mapping_complete": True,
            "header": {"external": False, "names": col_headers},
            "source_line_ids": line_ids,
            "verification": "booktabs_extracted_verify_if_complex" if not has_merged_headers else "merged_header_extracted_verify_visual",
        }
        table_obj["html"] = render_table_html(table_obj)
        tables.append(table_obj)

    return tables


def extract_borderless_caption_tables(
    page_record: dict[str, Any],
    existing_tables: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fallback detector for rule-less tables directly below a 'Table N' / '表 N' caption."""
    pno = int(page_record["page"])
    page_height = max(1.0, float(page_record.get("height") or 800.0))
    page_width = max(1.0, float(page_record.get("width") or 600.0))
    existing_boxes = [t["bbox"] for t in existing_tables if int(t["page"]) == pno]

    captions = [
        b for b in page_record.get("blocks", [])
        if b.get("type") == "text" and TABLE_CAPTION_RE.match(b.get("text", ""))
    ]
    new_tables: list[dict[str, Any]] = []
    for cap in captions:
        cy1 = float(cap["bbox"][3])
        # Skip if an existing table already sits within 90pt below or above this caption
        if any(abs(float(tb[1]) - cy1) <= 90.0 or abs(float(tb[3]) - float(cap["bbox"][1])) <= 90.0 for tb in existing_boxes):
            continue
        # Scan spans below caption down to next heading/large prose paragraph or +280pt
        region = [max(0.0, float(cap["bbox"][0]) - 20.0), cy1 + 2.0, min(page_width, max(float(cap["bbox"][2]) + 40.0, page_width * 0.92)), min(page_height * 0.92, cy1 + 280.0)]
        spans = _collect_table_spans(page_record, region)
        rows = _cluster_spans_into_rows(spans)
        tabular_rows: list[list[dict[str, Any]]] = []
        for r in rows:
            chunks = _cluster_row_tokens(r, gap_factor=0.95)
            # Stop once we hit normal dense prose after collecting at least 2 tabular rows
            if len(chunks) == 1 and len(chunks[0]["text"].split()) >= 10:
                if len(tabular_rows) >= 2:
                    break
                else:
                    tabular_rows = []
                    continue
            if len(chunks) >= 2:
                tabular_rows.append(chunks)
            elif tabular_rows:
                # Could be a footnote or end of table
                break
        if len(tabular_rows) < 2:
            continue
        all_boxes = [c["bbox"] for r in tabular_rows for c in r]
        t_box = bbox_union(all_boxes)
        col_slots = _infer_column_intervals(tabular_rows[1:], t_box[0], t_box[2])
        if len(col_slots) < 2:
            col_slots = _infer_column_intervals(tabular_rows, t_box[0], t_box[2])
        if len(col_slots) < 2:
            continue
        grid, cell_objects, line_ids = _build_grid_from_rows(tabular_rows[:1], tabular_rows[1:], col_slots, [])
        col_headers = _flatten_column_headers(grid, cell_objects, 1)
        tbl = {
            "id": f"p{pno:04d}_tb{len(new_tables) + 1:02d}",
            "page": pno,
            "bbox": t_box,
            "coordinate_space": "displayed_page_top_left",
            "engine": "borderless_spatial_fallback",
            "row_count": len(grid),
            "column_count": len(col_slots),
            "header_row_count": 1,
            "column_headers": col_headers,
            "has_merged_cells": any(int(c.get("colspan", 1)) > 1 or c.get("rowspan_candidate") for c in cell_objects),
            "rows": grid,
            "cell_objects": cell_objects,
            "cell_mapping_complete": True,
            "header": {"external": False, "names": col_headers},
            "source_line_ids": line_ids,
            "verification": "borderless_inferred_requires_visual_check",
        }
        tbl["html"] = render_table_html(tbl)
        new_tables.append(tbl)
    return new_tables


def extract_with_pdfplumber(pdf_path: Path, page_numbers: Sequence[int]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tables: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    if not page_numbers:
        return tables, warnings
    try:
        import pdfplumber  # type: ignore
    except ImportError:
        return tables, warnings
    try:
        with pdfplumber.open(str(pdf_path)) as document:
            for page_number in page_numbers:
                try:
                    page = document.pages[page_number - 1]
                    found = page.find_tables()
                except Exception as exc:
                    warnings.append({"code": "table_extraction_error", "page": page_number, "message": str(exc)})
                    continue
                for table_index, table in enumerate(found, 1):
                    try:
                        rows = table.extract()
                        tables.append({
                            "id": f"p{page_number:04d}_pl{table_index:02d}",
                            "page": page_number,
                            "bbox": bbox_round(table.bbox),
                            "coordinate_space": "displayed_page_top_left",
                            "engine": "pdfplumber.find_tables",
                            "row_count": len(rows),
                            "column_count": max((len(row) for row in rows), default=0),
                            "header_row_count": 1 if len(rows) >= 2 else 0,
                            "rows": rows,
                            "cells": [bbox_round(cell) if cell else None for row in table.rows for cell in row.cells],
                            "header": None,
                            "source_line_ids": [],
                            "verification": "engine_extracted_requires_visual_check",
                        })
                    except Exception as exc:
                        warnings.append({"code": "table_extraction_error", "page": page_number, "table_index": table_index, "message": str(exc)})
    except Exception as exc:
        warnings.append({"code": "pdfplumber_error", "message": str(exc)})
    return tables, warnings


def _table_quality_score(table: dict[str, Any]) -> tuple[int, int, int]:
    """Score a candidate table grid to prefer genuine multi-column structured grids over collapsed 1-col grids."""
    cols = int(table.get("column_count") or 0)
    rows = int(table.get("row_count") or 0)
    non_empty = sum(1 for r in (table.get("rows") or []) for v in r if v not in (None, ""))
    multi_col_bonus = 1 if cols >= 2 and rows >= 2 else 0
    return (multi_col_bonus, cols * rows, non_empty)


def reconcile_tables(
    primary: list[dict[str, Any]],
    candidates: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Deduplicate overlapping table regions across engines, preferring richer multi-column grids."""
    merged = list(primary)
    for cand in candidates:
        pno = int(cand["page"])
        same_page = [t for t in merged if int(t["page"]) == pno]
        matched = None
        for existing in same_page:
            iou = box_iou(existing["bbox"], cand["bbox"])
            c1 = box_containment(cand["bbox"], existing["bbox"])
            c2 = box_containment(existing["bbox"], cand["bbox"])
            if iou >= 0.55 or max(c1, c2) >= 0.80:
                matched = existing
                break
        if matched is None:
            merged.append(dict(cand))
        else:
            # Replace if candidate is clearly superior:
            # 1) PyMuPDF collapsed columns (<2 cols) while Booktabs found >=2 cols, OR
            # 2) PyMuPDF squashed Booktabs body rows into multi-newline cells while Booktabs cleanly split them!
            matched_has_squashed_rows = any(
                "\n" in str(v or "") for r in (matched.get("rows") or []) for v in r
            )
            cand_unsquashes_rows = (
                cand.get("engine") == "booktabs_vector_rules"
                and matched_has_squashed_rows
                and int(cand.get("row_count") or 0) > int(matched.get("row_count") or 0)
                and int(cand.get("column_count") or 0) >= int(matched.get("column_count") or 0)
            )
            if _table_quality_score(cand) > _table_quality_score(matched) and (
                int(matched.get("column_count") or 0) < 2 <= int(cand.get("column_count") or 0)
                or cand_unsquashes_rows
            ):
                old_snapshot = {
                    "engine": matched["engine"],
                    "bbox": matched["bbox"],
                    "rows": matched.get("rows"),
                }
                idx = merged.index(matched)
                replacement = dict(cand)
                replacement["fallback_review_candidate"] = old_snapshot
                merged[idx] = replacement
            elif matched.get("rows") != cand.get("rows"):
                matched["fallback_review_candidate"] = {
                    "engine": cand["engine"],
                    "bbox": cand["bbox"],
                    "rows": cand.get("rows"),
                }

    # Assign stable deterministic page-local IDs sorted top-to-bottom
    merged.sort(key=lambda t: (int(t["page"]), float(t["bbox"][1]), float(t["bbox"][0])))
    per_page_counter: dict[int, int] = {}
    for tbl in merged:
        pno = int(tbl["page"])
        per_page_counter[pno] = per_page_counter.get(pno, 0) + 1
        tbl["id"] = f"p{pno:04d}_t{per_page_counter[pno]:02d}"
    return merged


def enrich_table_cells_and_annotations(
    tables: Sequence[dict[str, Any]],
    pages: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build complete cell_objects, map source_line_ids via span intersection, attach captions & footnotes."""
    warnings: list[dict[str, Any]] = []
    page_by_number = {int(page["page"]): page for page in pages}

    for table in tables:
        pno = int(table["page"])
        page = page_by_number.get(pno)
        rows = table.get("rows") or []
        row_count = len(rows)
        col_count = max((len(r) for r in rows), default=0)
        table["row_count"] = row_count
        table["column_count"] = col_count

        # Build cell_objects for PyMuPDF / pdfplumber tables that don't already have rich cell_objects
        if not table.get("cell_objects"):
            raw_cells = table.get("cells") or []
            geom_complete = len(raw_cells) == row_count * col_count
            table["cell_mapping_complete"] = geom_complete
            table["cell_objects"] = []
            if not geom_complete and raw_cells:
                warnings.append({
                    "code": "table_cell_geometry_unresolved",
                    "page": pno,
                    "table_id": table["id"],
                    "message": "Flat cell geometry does not match the extracted matrix; values are retained but cell boxes require visual review.",
                })
            hdr_count = int(table.get("header_row_count") or (1 if table.get("header") and table["header"].get("names") else 0))
            table["header_row_count"] = hdr_count
            for r_idx, row in enumerate(rows):
                for c_idx in range(col_count):
                    c_box = raw_cells[r_idx * col_count + c_idx] if geom_complete else None
                    val = row[c_idx] if c_idx < len(row) else None
                    lids: list[str] = []
                    if page is not None and c_box:
                        for blk in page["blocks"]:
                            if blk["type"] != "text":
                                continue
                            for ln in blk.get("lines", []):
                                # Match by span intersection OR line center inside cell
                                if point_in_box(box_center(ln["bbox"]), c_box, margin=1.5) or any(
                                    point_in_box(box_center(sp["bbox"]), c_box, margin=1.5)
                                    for sp in ln.get("spans", [])
                                    if str(sp.get("text", "")).strip()
                                ):
                                    if ln["id"] not in lids:
                                        lids.append(ln["id"])
                    table["cell_objects"].append({
                        "row": r_idx + 1,
                        "column": c_idx + 1,
                        "rowspan": 1,
                        "colspan": 1,
                        "is_header": r_idx < hdr_count,
                        "value": val,
                        "raw_value": val,
                        "is_null": val is None,
                        "bbox": c_box,
                        "source_line_ids": lids,
                        "geometry_status": "engine_returned" if c_box else "unresolved",
                    })
            if not table.get("column_headers"):
                table["column_headers"] = _flatten_column_headers(rows, table["cell_objects"], hdr_count)
            table["html"] = render_table_html(table)

        # Attach parent->child header_path on every cell & run grid slot conservation audit (keday5417 invariant)
        col_hdrs = list(table.get("column_headers") or [])
        cell_objs = list(table.get("cell_objects") or [])
        occupied: set[tuple[int, int]] = set()
        overlap_slots = 0
        span_sum = 0
        for co in cell_objs:
            r0 = int(co.get("row") or 1)
            c0 = int(co.get("column") or 1)
            if not co.get("is_header") and 1 <= c0 <= len(col_hdrs):
                h_str = str(col_hdrs[c0 - 1] or "").strip()
                co["header_path"] = [seg.strip() for seg in h_str.split("/") if seg.strip()] if h_str else []
            elif "header_path" not in co:
                co["header_path"] = []
            raw_cs = co.get("colspan")
            raw_rs = co.get("rowspan")
            if co.get("spanned_continuation") or (raw_cs is not None and int(raw_cs) == 0) or (raw_rs is not None and int(raw_rs) == 0):
                continue
            rs = max(1, int(raw_rs or 1))
            cs = max(1, int(raw_cs or 1))
            span_sum += rs * cs
            for rr in range(r0, r0 + rs):
                for cc in range(c0, c0 + cs):
                    if (rr, cc) in occupied:
                        overlap_slots += 1
                    else:
                        occupied.add((rr, cc))
        expected_slots = row_count * col_count
        pending_slots = max(0, expected_slots - len(occupied))
        slot_ok = (expected_slots > 0 and overlap_slots == 0 and (len(occupied) + pending_slots == expected_slots) and span_sum == len(occupied))
        table["grid_audit"] = {
            "expected_slots": expected_slots,
            "covered_slots": len(occupied),
            "span_sum": span_sum,
            "overlap_slots": overlap_slots,
            "pending_slots": pending_slots,
            "slot_conservation_ok": slot_ok,
        }
        if expected_slots > 0 and (overlap_slots > 0 or span_sum != len(occupied)):
            warnings.append({
                "code": "table_grid_slot_mismatch",
                "page": pno,
                "table_id": table["id"],
                "message": f"Table grid slot conservation warning (expected={expected_slots}, span_sum={span_sum}, overlaps={overlap_slots}); visually inspect cell spans.",
            })

        # Populate table-level source_line_ids & tag in-table blocks so document.md avoids garbled duplication
        if page is not None:
            if not table.get("source_line_ids"):
                lids_all: list[str] = []
                for blk in page["blocks"]:
                    if blk["type"] != "text":
                        continue
                    for ln in blk.get("lines", []):
                        if point_in_box(box_center(ln["bbox"]), table["bbox"], margin=2.0):
                            lids_all.append(ln["id"])
                table["source_line_ids"] = lids_all

            # Tag blocks strictly contained inside this table (still preserved verbatim in document.json!)
            for blk in page["blocks"]:
                if blk["type"] == "text" and box_containment(blk["bbox"], table["bbox"]) >= 0.72:
                    blk["in_table_id"] = table["id"]

            # Pair nearest Table caption (preferring above within 55pt, or below within 45pt)
            tx0, ty0, tx1, ty1 = [float(v) for v in table["bbox"]]
            best_cap = None
            for blk in page["blocks"]:
                if blk["type"] != "text" or blk.get("in_table_id"):
                    continue
                txt = blk.get("text", "").strip()
                m = TABLE_CAPTION_RE.match(txt)
                if not m:
                    continue
                bx0, by0, bx1, by1 = [float(v) for v in blk["bbox"]]
                # Must horizontally overlap the table
                if min(tx1, bx1) - max(tx0, bx0) <= 0:
                    continue
                if -5.0 <= ty0 - by1 <= 55.0:
                    dist = abs(ty0 - by1)
                    if best_cap is None or dist < best_cap[0]:
                        best_cap = (dist, blk, m.group(1))
                elif -5.0 <= by0 - ty1 <= 45.0:
                    dist = abs(by0 - ty1) + 15.0  # slightly prefer caption above
                    if best_cap is None or dist < best_cap[0]:
                        best_cap = (dist, blk, m.group(1))
            if best_cap is not None:
                _, cap_blk, tab_num = best_cap
                table["table_number"] = tab_num
                table["caption"] = cap_blk.get("rich_text") or cap_blk["text"]
                table["caption_block_id"] = cap_blk["id"]
                table["is_continuation_caption"] = bool(CONTINUATION_RE.search(cap_blk["text"]))
                table["html"] = render_table_html(table)

            # Attach table footnotes directly beneath bottom rule (within 32pt, smaller font or footnote prefix)
            footnotes: list[dict[str, Any]] = []
            for blk in page["blocks"]:
                if blk["type"] != "text" or blk.get("in_table_id") or blk.get("exclude_from_body"):
                    continue
                if blk["id"] == table.get("caption_block_id"):
                    continue
                bx0, by0, bx1, by1 = [float(v) for v in blk["bbox"]]
                if -2.0 <= by0 - ty1 <= 36.0 and min(tx1, bx1) - max(tx0, bx0) > 10.0:
                    txt = blk.get("text", "").strip()
                    if TABLE_FOOTNOTE_RE.match(txt) or (blk.get("font_size") and blk["font_size"] <= 8.5 and len(txt) <= 280):
                        footnotes.append({
                            "block_id": blk["id"],
                            "page": pno,
                            "text": blk.get("rich_text") or txt,
                            "bbox": blk["bbox"],
                        })
                        blk["role"] = "table_footnote"
                        blk["table_id"] = table["id"]
            if footnotes:
                table["footnotes"] = footnotes

    return warnings


def link_cross_page_tables(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Link cross-page continuation tables (preserving per-page tables) and build merged logical_tables."""
    if not tables:
        return []
    ordered = sorted(tables, key=lambda t: (int(t["page"]), float(t["bbox"][1])))

    def norm_row(row: Sequence[Any]) -> list[str]:
        return [re.sub(r"\s+", " ", str(v or "")).strip().lower() for v in row]

    for i in range(1, len(ordered)):
        prev = ordered[i - 1]
        curr = ordered[i]
        if int(curr["page"]) != int(prev["page"]) + 1:
            continue
        if int(curr.get("column_count") or 0) != int(prev.get("column_count") or 0) or int(curr.get("column_count") or 0) < 2:
            continue

        same_num = bool(prev.get("table_number") and curr.get("table_number") and prev["table_number"] == curr["table_number"])
        explicit_cont = bool(curr.get("is_continuation_caption"))
        # Check repeated header row
        prev_rows = prev.get("rows") or []
        curr_rows = curr.get("rows") or []
        repeated_header = False
        if prev_rows and curr_rows:
            prev_hdrs = [norm_row(r) for r in prev_rows[:max(1, int(prev.get("header_row_count") or 1))]]
            if norm_row(curr_rows[0]) in prev_hdrs:
                repeated_header = True
            elif prev.get("column_headers") and curr.get("column_headers"):
                # Match leaf header names (e.g., p2 had 2-level header Model/Top-1/Top-5, p3 repeats leaf row Model/Top-1/Top-5!)
                prev_leaf = [h.split("/")[-1].strip().lower() for h in prev["column_headers"]]
                curr_first = norm_row(curr_rows[0])
                matches = sum(1 for a, b in zip(prev_leaf, curr_first) if a == b and a)
                if matches >= max(2, len(prev_leaf) - 1):
                    repeated_header = True

        uncaptioned_top = not curr.get("caption") and float(curr["bbox"][1]) < 180.0
        if same_num or explicit_cont or (repeated_header and (uncaptioned_top or not curr.get("table_number"))):
            curr["continuation_of"] = prev["id"]
            curr["continuation_basis"] = [
                reason for reason, flag in (
                    ("same_table_number", same_num),
                    ("continuation_caption", explicit_cont),
                    ("repeated_header_row", repeated_header),
                    ("top_of_next_page", uncaptioned_top),
                ) if flag
            ]
            curr["repeated_header_detected"] = repeated_header

    # Build merged logical_tables list (only groups with >=2 segments are merged; all tables remain intact!)
    by_id = {t["id"]: t for t in ordered}
    children: dict[str, list[dict[str, Any]]] = {}
    roots: list[dict[str, Any]] = []
    for t in ordered:
        parent_id = t.get("continuation_of")
        if parent_id and parent_id in by_id:
            children.setdefault(parent_id, []).append(t)
        else:
            roots.append(t)

    logical_tables: list[dict[str, Any]] = []
    for root in roots:
        chain = [root]
        cur = root
        while cur["id"] in children:
            nxt = children[cur["id"]][0]
            chain.append(nxt)
            cur = nxt
        if len(chain) < 2:
            continue
        merged_rows: list[dict[str, Any]] = []
        for idx_seg, seg in enumerate(chain):
            seg_rows = seg.get("rows") or []
            skip = 0
            if idx_seg > 0 and seg.get("repeated_header_detected"):
                skip = max(1, int(seg.get("header_row_count") or 1))
            for r_idx, row in enumerate(seg_rows):
                if r_idx < skip:
                    continue
                row_cells = [c for c in seg.get("cell_objects", []) if c["row"] == r_idx + 1]
                lids = list(dict.fromkeys(lid for c in row_cells for lid in c.get("source_line_ids", [])))
                merged_rows.append({
                    "page": seg["page"],
                    "source_table_id": seg["id"],
                    "source_row": r_idx + 1,
                    "is_header": idx_seg == 0 and r_idx < int(seg.get("header_row_count") or 0),
                    "values": row,
                    "source_line_ids": lids,
                })
        logical_tables.append({
            "logical_id": f"{root['id']}_merged",
            "table_number": root.get("table_number"),
            "caption": root.get("caption"),
            "pages": [seg["page"] for seg in chain],
            "segment_table_ids": [seg["id"] for seg in chain],
            "column_count": root.get("column_count"),
            "column_headers": root.get("column_headers"),
            "row_count": len(merged_rows),
            "rows": merged_rows,
            "verification": "cross_page_linked_verify_continuation",
        })
    return logical_tables


def markdown_escape_cell(value: Any) -> str:
    if value is None:
        return "<null>"
    return str(value).replace("|", "\\|").replace("\r", "").replace("\n", "<br>")


def render_single_table_markdown(table: dict[str, Any]) -> list[str]:
    """Render one table as clean Markdown lines (using detected headers when available)."""
    rows = table.get("rows") or []
    ncols = max((len(r) for r in rows), default=0)
    if not rows or ncols == 0:
        return ["No cell matrix returned."]
    hdr_count = int(table.get("header_row_count") or 0)
    headers = table.get("column_headers") or []
    lines: list[str] = []
    if hdr_count > 0 and len(headers) == ncols:
        lines.append("| " + " | ".join(markdown_escape_cell(h) for h in headers) + " |")
        lines.append("| " + " | ".join("---" for _ in range(ncols)) + " |")
        data_rows = rows[hdr_count:]
    else:
        lines.append("| " + " | ".join(f"Column {i + 1}" for i in range(ncols)) + " |")
        lines.append("| " + " | ".join("---" for _ in range(ncols)) + " |")
        data_rows = rows
    for row in data_rows:
        padded = list(row) + [None] * (ncols - len(row))
        lines.append("| " + " | ".join(markdown_escape_cell(cell) for cell in padded) + " |")
    return lines


def tables_markdown(tables: Sequence[dict[str, Any]], logical_tables: Sequence[dict[str, Any]] = ()) -> str:
    output = [
        "# Extracted Tables",
        "",
        "`<null>` denotes a JSON null cell (not source text); empty string cells render blank. Multi-level headers are flattened with `/` in Markdown and preserved with exact `colspan`/`rowspan` in the companion HTML block and `tables.json`.",
        "",
    ]
    if not tables:
        output.extend(["No table structure was extracted. Inspect `qc_report.json` and the rendered PDF before concluding that no tables exist.", ""])
        return "\n".join(output)

    for table in tables:
        title = f"## {table['id']} — PDF page {table['page']}"
        if table.get("table_number"):
            title += f" (Table {table['table_number']})"
        if table.get("continuation_of"):
            title += f" [continuation of `{table['continuation_of']}`]"
        output.append(title)
        output.append("")
        if table.get("caption"):
            output.append(f"**Caption:** {table['caption']}")
            output.append("")
        output.append(
            f"<!-- bbox: {table['bbox']}; engine: {table['engine']}; rows: {table['row_count']}; cols: {table['column_count']}; verification: {table['verification']} -->"
        )
        output.append("")
        output.extend(render_single_table_markdown(table))
        output.append("")
        if table.get("has_merged_cells") and table.get("html"):
            output.extend(["<details><summary>HTML structure (preserves colspan/rowspan)</summary>", "", table["html"], "", "</details>", ""])
        if table.get("footnotes"):
            output.append("**Table Footnotes:**")
            for fn in table["footnotes"]:
                output.append(f"- [{fn['block_id']}] {fn['text']}")
            output.append("")

    if logical_tables:
        output.extend(["---", "", "# Cross-Page Merged Logical Tables", ""])
        for lt in logical_tables:
            output.append(f"## {lt['logical_id']} — Pages {lt['pages']} (segments: {', '.join(lt['segment_table_ids'])})")
            output.append("")
            if lt.get("caption"):
                output.append(f"**Caption:** {lt['caption']}")
                output.append("")
            ncols = int(lt.get("column_count") or 0)
            headers = lt.get("column_headers") or [f"Column {i + 1}" for i in range(ncols)]
            output.append("| Page | " + " | ".join(markdown_escape_cell(h) for h in headers) + " |")
            output.append("|---:|" + "|".join("---" for _ in range(ncols)) + "|")
            for row_rec in lt.get("rows", []):
                if row_rec.get("is_header"):
                    continue
                vals = list(row_rec["values"]) + [None] * (ncols - len(row_rec["values"]))
                output.append(f"| p.{row_rec['page']} | " + " | ".join(markdown_escape_cell(v) for v in vals) + " |")
            output.append("")

    return "\n".join(output)
