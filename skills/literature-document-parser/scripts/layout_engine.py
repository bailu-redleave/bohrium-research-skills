#!/usr/bin/env python3
"""Multi-column gutter detection, spanning-band reading order, margin filtering, and continuation linking."""

from __future__ import annotations

import re
import statistics
from typing import Any, Sequence

from pdf_utils import (
    bbox_round,
    bbox_union,
    box_center,
    box_containment,
    is_cjk,
    join_positioned_words,
    nonempty_count,
    normalized_running_text,
)

PAGE_NUMBER_RE = re.compile(
    r"^\s*(?:[-–—]\s*)?(?:page\s*)?(?:S?\d+|[ivxlc]{1,6})(?:\s*(?:/|of)\s*\d+)?(?:\s*[-–—])?\s*$",
    re.I,
)
JOURNAL_BANNER_RE = re.compile(
    r"(?:doi\s*:|https?://doi\.org|©|copyright|issn|e-?issn|isbn|all rights reserved|"
    r"journal\s+of|proceedings\s+of|transactions\s+on|preprint|submitted\s+to|"
    r"published\s+(?:online|by|in)|received\s+\d|accepted\s+\d|available\s+online|"
    r"elsevier|springer|wiley|ieee|acm\s|nature\s|arxiv\s*:\s*\d{4}\.\d{4,5}|"
    r"vol\.\s*\d+|第\s*\d+\s*卷|第\s*\d+\s*期|收稿日期)",
    re.I,
)
STRICT_COPYRIGHT_FOOTER_RE = re.compile(
    r"(?:©|copyright\s+(?:©|\d{4})|all rights reserved|e-?issn\s*[:\d]|preprint\.?\s*under\s+review)",
    re.I,
)
ARXIV_STAMP_RE = re.compile(r"arxiv\s*:\s*\d{4}\.\d{4,5}", re.I)
LINE_NUM_ONLY_RE = re.compile(r"^\s*\d{1,4}\s*$")
SENTENCE_END_RE = re.compile(r'[.?!:。？！；\]\)"”’]\s*$')


def block_font_size(block: dict[str, Any]) -> float | None:
    sizes = [
        (float(span["size"]), nonempty_count(str(span.get("text", ""))))
        for line in block.get("lines", [])
        for span in line.get("spans", [])
        if span.get("size") is not None and nonempty_count(str(span.get("text", ""))) > 0
    ]
    if not sizes:
        return None
    expanded = [size for size, count in sizes for _ in range(min(count, 60))]
    return statistics.median(expanded) if expanded else None


def block_is_bold(block: dict[str, Any]) -> bool:
    spans = [span for line in block.get("lines", []) for span in line.get("spans", [])]
    characters = sum(nonempty_count(str(span.get("text", ""))) for span in spans)
    bold = sum(nonempty_count(str(span.get("text", ""))) for span in spans if span.get("bold"))
    return characters > 0 and bold / characters >= 0.5


def block_is_vertical(block: dict[str, Any]) -> bool:
    """Return True if a text block is predominantly rotated ~90 degrees (vertical margin text)."""
    lines = block.get("lines", [])
    if not lines:
        return False
    vertical_count = 0
    directed_count = 0
    for line in lines:
        d = line.get("dir")
        if d and len(d) == 2:
            directed_count += 1
            if abs(float(d[1])) >= 0.75 and abs(float(d[0])) <= 0.5:
                vertical_count += 1
    if directed_count > 0:
        return vertical_count / directed_count >= 0.6
    # Fallback geometry heuristic when dir is unavailable: very tall & very narrow single-line block
    x0, y0, x1, y1 = [float(v) for v in block["bbox"]]
    w = max(1.0, x1 - x0)
    h = max(1.0, y1 - y0)
    return len(lines) == 1 and h > 4.5 * w and h > 60.0 and w < 28.0


def classify_running_and_margin_blocks(pages: Sequence[dict[str, Any]]) -> float | None:
    """Identify headers, footers, page numbers, rotated watermarks, and margin line numbers.

    Returns estimated document body font size (or None if font metrics are unavailable).
    """
    all_sizes: list[float] = []
    running_candidates: dict[tuple[str, str], set[int]] = {}
    first_line_running: dict[tuple[str, str], set[int]] = {}

    for page in pages:
        width = max(1.0, float(page["width"]))
        height = max(1.0, float(page["height"]))
        for block in page["blocks"]:
            if block["type"] != "text":
                continue
            block["font_size"] = block_font_size(block)
            block["bold_fraction_based"] = block_is_bold(block)
            block["exclude_from_body"] = False
            text = block.get("text", "").strip()
            if not text:
                continue
            cx, cy = box_center(block["bbox"])
            x0, y0, x1, y1 = [float(v) for v in block["bbox"]]
            region = "header" if cy < height * 0.09 else "footer" if cy > height * 0.91 else "body"
            block["layout_region"] = region

            # Check vertical margin watermark (e.g., arXiv side stamp)
            near_side_edge = x1 < width * 0.12 or x0 > width * 0.88
            if near_side_edge and (block_is_vertical(block) or ARXIV_STAMP_RE.search(text)):
                block["role"] = "margin_watermark"
                block["exclude_from_body"] = True
                block["role_basis"] = "rotated_or_edge_watermark"
                continue

            # Check reviewer line-number strip in outer 8% margin
            near_narrow_edge = x1 < width * 0.08 or x0 > width * 0.92
            if near_narrow_edge and block.get("lines"):
                if all(LINE_NUM_ONLY_RE.match(ln.get("text", "")) for ln in block["lines"]) and len(block["lines"]) >= 2:
                    block["role"] = "line_number"
                    block["exclude_from_body"] = True
                    block["role_basis"] = "margin_line_numbers"
                    continue

            if block["font_size"] is not None:
                # Weight by char count roughly via block inclusion
                all_sizes.append(block["font_size"])

            if region != "body":
                norm = normalized_running_text(text)
                if len(norm) >= 2:
                    running_candidates.setdefault((region, norm), set()).add(page["page"])
                first_line = text.splitlines()[0].strip()
                norm_first = normalized_running_text(first_line)
                if len(norm_first) >= 6:
                    first_line_running.setdefault((region, norm_first), set()).add(page["page"])

    body_size = statistics.median(all_sizes) if all_sizes else None

    # Mark repeated running headers & footers (including first-line match so page-1 banner + DOI matches p2 banner)
    repeated_full = {key for key, pset in running_candidates.items() if len(pset) >= 2}
    repeated_first = {key for key, pset in first_line_running.items() if len(pset) >= 2}

    for page in pages:
        height = max(1.0, float(page["height"]))
        for block in page["blocks"]:
            if block["type"] != "text" or block.get("exclude_from_body"):
                continue
            text = block.get("text", "").strip()
            if not text:
                continue
            region = block.get("layout_region", "body")
            if region not in ("header", "footer"):
                continue
            norm = normalized_running_text(text)
            first_norm = normalized_running_text(text.splitlines()[0].strip())
            if (region, norm) in repeated_full or (region, first_norm) in repeated_first:
                block["role"] = region
                block["exclude_from_body"] = True
                block["role_basis"] = "repeated_running_text"
                continue

            cx, cy = box_center(block["bbox"])
            if PAGE_NUMBER_RE.match(text) and (cy < height * 0.085 or cy > height * 0.915):
                block["role"] = region
                block["exclude_from_body"] = True
                block["role_basis"] = "page_number_pattern"
                continue

            # Single-page journal banner strictly at Page 1 top (<6.0%), or strict copyright notice at extreme bottom (>94.5%)
            # Never exclude bottom-of-page references or footnotes that merely mention IEEE/Nature/arXiv/DOI!
            sz = block.get("font_size")
            small_or_unknown = sz is None or body_size is None or sz <= body_size * 0.98
            is_p1_top_banner = int(page["page"]) == 1 and cy < height * 0.060 and JOURNAL_BANNER_RE.search(text)
            is_strict_bottom_copyright = cy > height * 0.945 and STRICT_COPYRIGHT_FOOTER_RE.search(text)
            if (is_p1_top_banner or is_strict_bottom_copyright) and small_or_unknown and len(text) <= 240:
                block["role"] = region
                block["exclude_from_body"] = True
                block["role_basis"] = "journal_banner_or_copyright"
                continue

    return body_size


def _line_horizontal_segments(line: dict[str, Any], min_split_gap: float = 14.0) -> list[list[float]]:
    """Split a line's spans into contiguous horizontal chunks separated by wide gaps (>= 14pt).

    This allows column gutter detection to see true column valleys even when PyMuPDF merged
    interleaved left-column and right-column text into a single line object.
    """
    spans = [s for s in (line.get("spans") or []) if str(s.get("text", "")).strip()]
    if not spans:
        return [[float(v) for v in line["bbox"]]]
    spans_sorted = sorted(spans, key=lambda s: float(s["bbox"][0]))
    segs: list[list[float]] = [[float(v) for v in spans_sorted[0]["bbox"]]]
    for sp in spans_sorted[1:]:
        bx0, by0, bx1, by1 = [float(v) for v in sp["bbox"]]
        if bx0 - segs[-1][2] >= min_split_gap:
            segs.append([bx0, by0, bx1, by1])
        else:
            segs[-1] = [min(segs[-1][0], bx0), min(segs[-1][1], by0), max(segs[-1][2], bx1), max(segs[-1][3], by1)]
    return segs


def detect_column_gutters(
    blocks: Sequence[dict[str, Any]],
    page_width: float,
    page_height: float,
    table_bboxes: Sequence[Sequence[float]] = (),
) -> list[float]:
    """Detect vertical column gutter x-coordinates using 1-pt horizontal occupancy projection.

    Splits wide intra-line gaps (>= 14pt) into segments so interleaved-stream PDFs where PyMuPDF
    merged left and right columns still reveal the true column gutter cleanly.
    Returns 0, 1 (2-column), or 2 (3-column) validated cut coordinates.
    """
    w_int = max(10, int(round(page_width)))
    occupancy = [0.0] * (w_int + 1)
    narrow_lines: list[list[float]] = []

    for block in blocks:
        if block.get("type") != "text" or block.get("exclude_from_body"):
            continue
        if block.get("role") in ("title", "authors", "affiliation", "keywords", "abstract", "caption", "footnote", "table_footnote"):
            continue
        if any(box_containment(block["bbox"], tb) >= 0.60 for tb in table_bboxes):
            continue
        for line in block.get("lines", []):
            for x0, y0, x1, y1 in _line_horizontal_segments(line):
                lw = x1 - x0
                lh = max(1.0, y1 - y0)
                if lw <= 1.0 or lw > page_width * 0.54:
                    continue
                narrow_lines.append([x0, y0, x1, y1])
                ix0 = max(0, min(w_int, int(round(x0 + 1.0))))
                ix1 = max(0, min(w_int, int(round(x1 - 1.0))))
                if ix1 <= ix0:
                    ix0 = max(0, min(w_int, int(round(x0))))
                    ix1 = max(ix0 + 1, min(w_int, int(round(x1))))
                for x in range(ix0, ix1):
                    occupancy[x] += lh

    if len(narrow_lines) < 4:
        return []

    max_occ = max(occupancy) if occupancy else 0.0
    if max_occ <= 0.0:
        return []

    # Tolerate tiny noise (<= 1 stray line when column peaks are >= 3x taller)
    valley_thresh = max(max_occ * 0.05, 14.0 if max_occ >= 45.0 else 0.0)
    min_gutter_w = max(8.0, page_width * 0.012)

    # Extract contiguous valley runs
    valleys: list[tuple[int, int]] = []
    in_valley = False
    v_start = 0
    for x in range(w_int):
        if occupancy[x] <= valley_thresh:
            if not in_valley:
                v_start = x
                in_valley = True
        else:
            if in_valley:
                if x - v_start >= min_gutter_w:
                    valleys.append((v_start, x))
                in_valley = False

    def validate_cut(cut_x: float, low_x: float = 0.0, high_x: float = page_width) -> bool:
        left_lines = [ln for ln in narrow_lines if low_x <= (ln[0] + ln[2]) / 2.0 < cut_x and ln[2] <= cut_x + 4.0]
        right_lines = [ln for ln in narrow_lines if cut_x <= (ln[0] + ln[2]) / 2.0 <= high_x and ln[0] >= cut_x - 4.0]
        if len(left_lines) < 2 or len(right_lines) < 2:
            return False
        # Verify vertical y-overlap between left and right columns (true side-by-side columns share y-range!)
        ly0 = min(ln[1] for ln in left_lines)
        ly1 = max(ln[3] for ln in left_lines)
        ry0 = min(ln[1] for ln in right_lines)
        ry1 = max(ln[3] for ln in right_lines)
        y_overlap = min(ly1, ry1) - max(ly0, ry0)
        min_col_span = max(12.0, min(ly1 - ly0, ry1 - ry0))
        if y_overlap < min(25.0, min_col_span * 0.30):
            return False
        # Both sides should have non-trivial width (reject tiny equation-number column!)
        left_max_w = max(ln[2] - ln[0] for ln in left_lines)
        right_max_w = max(ln[2] - ln[0] for ln in right_lines)
        if min(left_max_w, right_max_w) < page_width * 0.14:
            return False
        return True

    # Try 3-column first (two gutters around ~33% and ~67%)
    g3_left = [(s, e) for s, e in valleys if page_width * 0.24 <= (s + e) / 2.0 <= page_width * 0.42]
    g3_right = [(s, e) for s, e in valleys if page_width * 0.58 <= (s + e) / 2.0 <= page_width * 0.76]
    if g3_left and g3_right:
        c1 = sum(max(g3_left, key=lambda v: v[1] - v[0])) / 2.0
        c2 = sum(max(g3_right, key=lambda v: v[1] - v[0])) / 2.0
        if validate_cut(c1, 0.0, c2) and validate_cut(c2, c1, page_width):
            return [round(c1, 2), round(c2, 2)]

    # Try 2-column (one gutter around ~35%-65%)
    g2 = [(s, e) for s, e in valleys if page_width * 0.35 <= (s + e) / 2.0 <= page_width * 0.65]
    if g2:
        # Prefer widest valley closest to center
        best = max(g2, key=lambda v: (v[1] - v[0]) - abs((v[0] + v[1]) / 2.0 - page_width / 2.0) * 0.15)
        cut = (best[0] + best[1]) / 2.0
        if validate_cut(cut):
            return [round(cut, 2)]

    return []


def split_cross_column_blocks(
    page: dict[str, Any],
    gutters: Sequence[float],
    table_bboxes: Sequence[Sequence[float]] = (),
) -> None:
    """Split text blocks accidentally merged across a column gutter by PyMuPDF.

    Only splits when ZERO lines in the block continuously cross the gutter
    (i.e. every line either lies strictly on one side OR has a large horizontal gap >= 14pt at the gutter).
    """
    if not gutters:
        return
    cut_x = gutters[0] if len(gutters) == 1 else None
    if cut_x is None:
        return  # Conservative: only auto-split unambiguous 2-column merges

    new_blocks: list[dict[str, Any]] = []
    for block in page["blocks"]:
        if block.get("type") != "text" or block.get("exclude_from_body"):
            new_blocks.append(block)
            continue
        if any(box_containment(block["bbox"], tb) >= 0.50 for tb in table_bboxes):
            new_blocks.append(block)
            continue
        bx0, _, bx1, _ = [float(v) for v in block["bbox"]]
        if not (bx0 < cut_x - 6.0 and bx1 > cut_x + 6.0):
            new_blocks.append(block)
            continue

        # Test whether every line cleanly separates around cut_x
        left_lines: list[dict[str, Any]] = []
        right_lines: list[dict[str, Any]] = []
        can_split = True
        for line in block.get("lines", []):
            lx0, _, lx1, _ = [float(v) for v in line["bbox"]]
            if lx1 <= cut_x + 3.0:
                left_lines.append(line)
                continue
            if lx0 >= cut_x - 3.0:
                right_lines.append(line)
                continue
            # Line straddles cut_x: check its spans
            spans = line.get("spans", [])
            if not spans:
                can_split = False
                break
            l_spans = [s for s in spans if float(s["bbox"][2]) <= cut_x + 3.0]
            r_spans = [s for s in spans if float(s["bbox"][0]) >= cut_x - 3.0]
            if len(l_spans) + len(r_spans) != len(spans) or not l_spans or not r_spans:
                can_split = False
                break
            l_max_x = max(float(s["bbox"][2]) for s in l_spans)
            r_min_x = min(float(s["bbox"][0]) for s in r_spans)
            if r_min_x - l_max_x < 14.0:
                can_split = False
                break
            left_lines.append({
                "id": f"{line['id']}_L",
                "bbox": bbox_union([s["bbox"] for s in l_spans]),
                "text": join_positioned_words(l_spans),
                "spans": l_spans,
                "dir": line.get("dir"),
                "wmode": line.get("wmode"),
            })
            right_lines.append({
                "id": f"{line['id']}_R",
                "bbox": bbox_union([s["bbox"] for s in r_spans]),
                "text": join_positioned_words(r_spans),
                "spans": r_spans,
                "dir": line.get("dir"),
                "wmode": line.get("wmode"),
            })

        if can_split and left_lines and right_lines:
            for suffix, subset in (("L", left_lines), ("R", right_lines)):
                clone = dict(block)
                clone["id"] = f"{block['id']}_{suffix}"
                clone["lines"] = subset
                clone["bbox"] = bbox_union([ln["bbox"] for ln in subset])
                clone["text"] = "\n".join(ln["text"] for ln in subset)
                clone["character_count"] = nonempty_count(clone["text"])
                clone["split_from_block_id"] = block["id"]
                new_blocks.append(clone)
        else:
            new_blocks.append(block)
    page["blocks"] = new_blocks


def _projection_gaps(items: Sequence[dict[str, Any]], axis: int, minimum: float, inset: float = 0.0) -> list[tuple[float, float, float]]:
    start_index, end_index = (0, 2) if axis == 0 else (1, 3)
    intervals = []
    for item in items:
        s = float(item["bbox"][start_index]) + inset
        e = float(item["bbox"][end_index]) - inset
        if e <= s:
            s, e = float(item["bbox"][start_index]), float(item["bbox"][end_index])
        intervals.append((s, e))
    intervals.sort()
    if len(intervals) < 2:
        return []
    gaps: list[tuple[float, float, float]] = []
    current_end = intervals[0][1]
    for start, end in intervals[1:]:
        if start - current_end >= minimum:
            gaps.append((current_end, start, start - current_end))
        current_end = max(current_end, end)
    return gaps


def _interval_coverage(items: Sequence[dict[str, Any]], low: float, high: float) -> float:
    if high <= low or not items:
        return 0.0
    intervals = sorted((max(low, float(item["bbox"][1])), min(high, float(item["bbox"][3]))) for item in items)
    covered = 0.0
    current_start, current_end = intervals[0]
    for start, end in intervals[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            covered += max(0.0, current_end - current_start)
            current_start, current_end = start, end
    covered += max(0.0, current_end - current_start)
    return min(1.0, covered / (high - low))


def _typical_block_height(blocks: Sequence[dict[str, Any]]) -> float:
    heights = [float(block["bbox"][3]) - float(block["bbox"][1]) for block in blocks if block.get("type") == "text"]
    return statistics.median(heights) if heights else 12.0


def reading_order_xy_cut(blocks: Sequence[dict[str, Any]], page_width: float, depth: int = 0) -> list[dict[str, Any]]:
    """Overlap-tolerant recursive XY-cut with spanning-element isolation."""
    if len(blocks) <= 1 or depth > 40:
        return sorted(blocks, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])))

    low_y = min(float(b["bbox"][1]) for b in blocks)
    high_y = max(float(b["bbox"][3]) for b in blocks)
    typical_h = _typical_block_height(blocks)

    # Check vertical column splits (with 1.5pt inset for overhang tolerance)
    v_gaps = _projection_gaps(blocks, axis=0, minimum=max(8.0, page_width * 0.012), inset=1.5)
    v_choices: list[tuple[float, float, list[dict[str, Any]], list[dict[str, Any]]]] = []
    for start, end, width in v_gaps:
        cut = (start + end) / 2.0
        left = [b for b in blocks if box_center(b["bbox"])[0] < cut]
        right = [b for b in blocks if box_center(b["bbox"])[0] >= cut]
        if not left or not right:
            continue
        if high_y - low_y > 6.0 * typical_h:
            cov = min(_interval_coverage(left, low_y, high_y), _interval_coverage(right, low_y, high_y))
            if cov < 0.15:
                continue
        else:
            cov = 1.0
        v_choices.append((width * max(0.05, cov), cut, left, right))

    h_gaps = _projection_gaps(blocks, axis=1, minimum=max(3.0, typical_h * 0.20), inset=0.5)
    grid_like = bool(
        h_gaps
        and v_choices
        and max(float(b["bbox"][2]) for b in blocks) - min(float(b["bbox"][0]) for b in blocks) < page_width * 0.60
        and all(b.get("type") == "text" and len(b.get("text", "").split()) <= 6 for b in blocks)
        and any(re.search(r"\d", b.get("text", "")) for b in blocks)
    )

    if v_choices and not grid_like:
        _, _, left, right = max(v_choices, key=lambda c: c[0])
        return reading_order_xy_cut(left, page_width, depth + 1) + reading_order_xy_cut(right, page_width, depth + 1)

    if h_gaps:
        # Isolate spanning blocks first before cutting inside multi-column whitespace
        spanning = [b for b in blocks if float(b["bbox"][2]) - float(b["bbox"][0]) >= page_width * 0.62]
        if spanning:
            s_separators = [
                g for g in h_gaps
                if any(abs(g[0] - float(sb["bbox"][3])) <= 3.0 or abs(g[1] - float(sb["bbox"][1])) <= 3.0 for sb in spanning)
            ]
        else:
            s_separators = []
        start, end, _ = max(s_separators or h_gaps, key=lambda g: g[2])
        cut = (start + end) / 2.0
        above = [b for b in blocks if box_center(b["bbox"])[1] < cut]
        below = [b for b in blocks if box_center(b["bbox"])[1] >= cut]
        if above and below:
            return reading_order_xy_cut(above, page_width, depth + 1) + reading_order_xy_cut(below, page_width, depth + 1)

    return sorted(blocks, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])))


def order_page_blocks(
    page: dict[str, Any],
    gutters: Sequence[float],
    table_bboxes: Sequence[Sequence[float]] = (),
) -> list[dict[str, Any]]:
    """Compute guaranteed-complete reading order using spanning-band + column-gutter partitioning.

    Every eligible block appears in the output exactly once.
    """
    eligible = [b for b in page["blocks"] if not b.get("exclude_from_body", False)]
    if len(eligible) <= 1:
        return list(eligible)

    page_width = max(1.0, float(page["width"]))

    if not gutters:
        ordered = reading_order_xy_cut(eligible, page_width)
    else:
        # Identify true spanning blocks:
        # - Titles, abstracts, captions, images, and front-matter span when crossing a gutter by > 6pt
        # - Body/formula blocks must extend >= 24pt into BOTH sides so a 10-20pt overhanging Col-1 equation
        #   never chops Col-2 in half.
        body_span_margin = min(24.0, page_width * 0.045)

        def crosses_gutter(block: dict[str, Any]) -> bool:
            x0, _, x1, _ = [float(v) for v in block["bbox"]]
            if block.get("type") == "image" or block.get("role") in ("title", "authors", "affiliation", "abstract", "keywords", "caption"):
                return any(x0 < g - 6.0 and x1 > g + 6.0 for g in gutters)
            return any((g - x0) >= body_span_margin and (x1 - g) >= body_span_margin for g in gutters)

        spanning = sorted(
            [b for b in eligible if crosses_gutter(b)],
            key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])),
        )
        non_spanning = [b for b in eligible if not crosses_gutter(b)]

        # Merge vertically overlapping spanning blocks into unified spanning bands
        span_bands: list[tuple[float, float, list[dict[str, Any]]]] = []
        for sb in spanning:
            sy0, sy1 = float(sb["bbox"][1]), float(sb["bbox"][3])
            if span_bands and sy0 <= span_bands[-1][1] + 2.0:
                prev_y0, prev_y1, grp = span_bands[-1]
                grp.append(sb)
                span_bands[-1] = (min(prev_y0, sy0), max(prev_y1, sy1), grp)
            else:
                span_bands.append((sy0, sy1, [sb]))

        def order_column_band(band_blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
            if len(band_blocks) <= 1:
                return band_blocks
            # Keep footnotes at the bottom of their column
            columns: dict[int, list[dict[str, Any]]] = {}
            for blk in band_blocks:
                cx = box_center(blk["bbox"])[0]
                col_idx = sum(1 for g in gutters if cx >= g)
                blk["column_index"] = col_idx
                columns.setdefault(col_idx, []).append(blk)
            result: list[dict[str, Any]] = []
            for col_idx in sorted(columns):
                col_blks = columns[col_idx]
                # Separate non-footnote and footnote blocks inside the column so footnotes trail column body
                body_part = [b for b in col_blks if b.get("role") != "footnote"]
                foot_part = [b for b in col_blks if b.get("role") == "footnote"]
                body_part.sort(key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])))
                foot_part.sort(key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])))
                result.extend(body_part)
                result.extend(foot_part)
            return result

        # Partition non-spanning blocks into vertical intervals between spanning bands
        ordered = []
        remaining = list(non_spanning)
        for band_y0, band_y1, s_group in span_bands:
            above = [b for b in remaining if box_center(b["bbox"])[1] < band_y0]
            remaining = [b for b in remaining if box_center(b["bbox"])[1] >= band_y0]
            ordered.extend(order_column_band(above))
            # If any narrow block sits vertically inside a spanning band (e.g., side label next to wide figure),
            # emit spanning group sorted top-to-bottom along with inside blocks by y0
            inside = [b for b in remaining if box_center(b["bbox"])[1] <= band_y1]
            remaining = [b for b in remaining if box_center(b["bbox"])[1] > band_y1]
            combined_span = sorted(s_group + inside, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])))
            for sb in s_group:
                sb["column_index"] = -1  # full/spanning
            ordered.extend(combined_span)
        ordered.extend(order_column_band(remaining))

    # Completeness safety invariant: never drop or duplicate a block!
    expected_ids = [b["id"] for b in eligible]
    actual_ids = [b["id"] for b in ordered]
    if len(actual_ids) != len(expected_ids) or set(actual_ids) != set(expected_ids):
        ordered = sorted(eligible, key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])))

    page["column_gutters"] = list(gutters)
    page["column_count_detected"] = len(gutters) + 1
    page["reading_order"] = [b["id"] for b in ordered]
    for idx, blk in enumerate(ordered):
        blk["reading_order"] = idx
    return ordered


def dehyphenate_lines(lines: Sequence[dict[str, Any]], use_rich: bool = True) -> str:
    """Build clean reading-flow text from lines without altering raw stored line["text"]."""
    out = ""
    for line in lines:
        txt = str(line.get("rich_text" if use_rich else "text", line.get("text", ""))).strip()
        if not txt:
            continue
        txt = txt.replace("\u00ad", "")
        if not out:
            out = txt
            continue
        # Join English hyphenated line break (e.g., "computa-" + "tional" -> "computational")
        if out.endswith("-") and not out.endswith("--") and txt[:1].islower():
            out = out[:-1] + txt
        elif is_cjk(out[-1:]) and is_cjk(txt[:1]):
            out += txt
        else:
            out += " " + txt
    return out


def link_paragraphs_and_continuations(pages: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build clean paragraph records and link cross-column / cross-page continuations."""
    continuations: list[dict[str, Any]] = []
    # Collect ordered body blocks across entire document
    ordered_body: list[tuple[int, dict[str, Any]]] = []
    for page in pages:
        block_by_id = {b["id"]: b for b in page["blocks"]}
        for bid in page.get("reading_order", []):
            blk = block_by_id[bid]
            if blk.get("type") != "text":
                continue
            blk["clean_text"] = dehyphenate_lines(blk.get("lines", []), use_rich=True)
            if blk.get("role") in ("body", "abstract") and not blk.get("in_table_id"):
                ordered_body.append((int(page["page"]), blk))

    for i in range(len(ordered_body) - 1):
        p1, b1 = ordered_body[i]
        p2, b2 = ordered_body[i + 1]
        # Only detect cross-column or cross-page continuations (or hyphen-broken consecutive blocks)
        c1 = b1.get("column_index")
        c2 = b2.get("column_index")
        is_boundary = (p2 == p1 + 1) or (p1 == p2 and c1 is not None and c2 is not None and c2 > c1)
        t1 = (b1.get("clean_text") or b1.get("text") or "").strip()
        t2 = (b2.get("clean_text") or b2.get("text") or "").strip()
        if not t1 or not t2:
            continue

        hyphen_join = t1.endswith("-") and not t1.endswith("--") and t2[:1].islower()
        sentence_cont = (
            is_boundary
            and not SENTENCE_END_RE.search(t1)
            and (t2[:1].islower() or t2[:1] in (",", ";", ")") or (is_cjk(t1[-1:]) and is_cjk(t2[:1])))
        )
        if hyphen_join or sentence_cont:
            kind = "hyphen_break" if hyphen_join else ("cross_page_continuation" if p2 > p1 else "cross_column_continuation")
            b1["continued_to_block_id"] = b2["id"]
            b2["continued_from_block_id"] = b1["id"]
            continuations.append({
                "from_page": p1,
                "from_block_id": b1["id"],
                "to_page": p2,
                "to_block_id": b2["id"],
                "kind": kind,
                "from_tail": t1[-40:],
                "to_head": t2[:40],
            })
    return continuations
