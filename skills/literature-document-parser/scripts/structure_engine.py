#!/usr/bin/env python3
"""Academic document structure engine: front-matter metadata, multi-level headings,
vector figure regions, captions, footnotes, and structured bibliography segmentation.
"""

from __future__ import annotations

import re
import statistics
from typing import Any, Sequence

from pdf_utils import (
    bbox_round,
    bbox_union,
    box_area,
    box_center,
    box_containment,
    nonempty_count,
    transformed_bbox,
)

CAPTION_RE = re.compile(
    r"^\s*((?:extended\s+data\s+|supplementary\s+)?(?:fig(?:ure)?\.?|table|tab\.|scheme|chart|algorithm|plate|图|附图|表|附表|续表))\s*([S]?\d+(?:[.-]\d+)*[a-z]?)",
    re.I,
)
COMMON_HEADING_RE = re.compile(
    r"^\s*(?:abstract|introduction|related\s+work|background|preliminaries|problem\s+formulation|"
    r"methods?|methodology|materials?\s+and\s+methods?|experimental(?:\s+setup|\s+results)?|experiments?|"
    r"results?(?:\s+and\s+discussion)?|discussion|conclusions?(?:\s+and\s+future\s+work)?|"
    r"limitations?|ethics\s+statement|broader\s+impact|reproducibility|"
    r"data\s+availability|code\s+availability|author\s+contributions?|competing\s+interests?|"
    r"references|bibliography|acknowledg(?:e)?ments?|appendix|supplementary(?:\s+information|\s+materials?)?|"
    r"supporting\s+information|"
    r"摘要|引言|绪论|相关工作|研究背景|材料与方法|方法|实验|实验设置|实验结果|结果|结果与分析|结果与讨论|"
    r"讨论|结论|结论与展望|局限性|致谢|参考文献|附录|补充材料)\s*$",
    re.I,
)
RUNIN_ABSTRACT_RE = re.compile(r"^\s*(?:abstract|摘要)\s*[:：—–-]\s*(.+)", re.I | re.S)
KEYWORDS_RE = re.compile(r"^\s*(?:key\s*words?|index\s+terms?|关键词)\s*[:：—–-]\s*(.+)", re.I | re.S)
ARABIC_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)[.)]?\s+([A-Za-z\u4e00-\u9fff][^\n]{0,130})$")
ROMAN_HEADING_RE = re.compile(r"^\s*([IVX]{1,4})\.\s+([A-Z\u4e00-\u9fff][^\n]{0,130})$")
APPENDIX_HEADING_RE = re.compile(
    r"^\s*(?:appendix|supplementary\s+(?:note|section|method)|附录)\s*([A-Z0-9]+)?(?:\s*[:.)—–-]?\s*(.*))$",
    re.I,
)
LETTER_SUBHEADING_RE = re.compile(r"^\s*([A-Z](?:\.\d+)+|[A-Z]\.)\s+([A-Z][^\n]{1,120})$")
CHINESE_L1_RE = re.compile(r"^\s*(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十0-9]+[章部篇]\s*)(.{1,80})$")
CHINESE_L2_RE = re.compile(r"^\s*(?:[（(][一二三四五六七八九十]+[）)]|第[一二三四五六七八九十0-9]+节\s*)(.{1,80})$")

AFFILIATION_HINT_RE = re.compile(
    r"(?:university|institute|department|dept\.|school\s+of|college\s+of|faculty\s+of|"
    r"laboratory|lab\b|center\s+for|centre\s+for|academy|hospital|research\s+center|"
    r"corporation|inc\.|ltd\.|@|大学|学院|研究所|实验室|中心|研究院|科学院|医院)",
    re.I,
)
MEASUREMENT_UNIT_RE = re.compile(
    r"^\s*\d+(?:\.\d+)?\s*(?:%|mg|kg|g|ml|mL|μL|uL|mm|cm|nm|μm|um|km|m|s|ms|ns|min|h|hr|hz|khz|mhz|ghz|"
    r"k|°c|ev|kev|mev|gev|v|mv|a|ma|w|mw|pa|kpa|mpa|gpa|mol|mmol|gb|mb|kb|tb|x\s*10|×\s*10)\b",
    re.I,
)
FOOTNOTE_START_RE = re.compile(
    r"^\s*(?:[*†‡§¶]\s*|corresponding\s+author|e-?mail\s*:|preprint\.|equal\s+contribution|"
    r"通讯作者|通信作者|基金项目|作者简介|收稿日期|\d{1,2}\s+(?:http|www\.|see\s|we\s|the\s|note|correspond))",
    re.I,
)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
ARXIV_RE = re.compile(r"\b(arXiv:\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+")
REF_NUMBERED_RE = re.compile(r"^\s*(?:\[(\d{1,4})\]|(\d{1,4})\.\s+|\((\d{1,4})\)\s+)")
REF_SECTION_RE = re.compile(r"(?:references|bibliography|参考文献)", re.I)
POST_REF_SECTION_RE = re.compile(r"(?:appendix|supplementary|supporting\s+information|附录|补充材料)", re.I)


def extract_vector_figure_regions(
    page: Any,
    fitz: Any,
    rotation_matrix: Any,
    page_number: int,
    page_width: float,
    page_height: float,
    table_bboxes: Sequence[Sequence[float]],
) -> list[dict[str, Any]]:
    """Cluster non-table PyMuPDF vector drawings into candidate vector figure regions."""
    try:
        drawings = page.get_drawings()
    except Exception:
        return []

    rects: list[list[float]] = []
    for d in drawings:
        r = d.get("rect")
        if r is None:
            continue
        box = transformed_bbox(fitz, rotation_matrix, [float(r.x0), float(r.y0), float(r.x1), float(r.y1)])
        w, h = box[2] - box[0], box[3] - box[1]
        # Skip page-border frames, tiny dots, and single thin horizontal/vertical rules
        if w > page_width * 0.94 and h > page_height * 0.90:
            continue
        if w < 3.0 and h < 3.0:
            continue
        if any(box_containment(box, tb) >= 0.55 for tb in table_bboxes):
            continue
        # Skip standalone horizontal rules (likely table/footnote/header rules) unless part of larger graphic
        if h <= 3.0 and w > 30.0:
            continue
        rects.append(box)

    if not rects:
        return []

    # Spatial-grid connected-component clustering in O(N) time (immune to 30k-point scatter plots)
    pad = 14.0
    cell_size = 28.0
    n = len(rects)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    grid: dict[tuple[int, int], list[int]] = {}
    for i, (ax0, ay0, ax1, ay1) in enumerate(rects):
        gx0 = int((ax0 - pad) // cell_size)
        gx1 = int((ax1 + pad) // cell_size)
        gy0 = int((ay0 - pad) // cell_size)
        gy1 = int((ay1 + pad) // cell_size)
        # Cap per-rect cell footprint for huge frames
        if (gx1 - gx0 + 1) * (gy1 - gy0 + 1) > 400:
            gx1 = min(gx1, gx0 + 19)
            gy1 = min(gy1, gy0 + 19)
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                bucket = grid.setdefault((gx, gy), [])
                # Connect to existing representative(s) in this cell if padded boxes actually touch
                for prev_idx in bucket[-8:]:
                    bx0, by0, bx1, by1 = rects[prev_idx]
                    if ax0 - pad <= bx1 and bx0 - pad <= ax1 and ay0 - pad <= by1 and by0 - pad <= ay1:
                        union(i, prev_idx)
                bucket.append(i)

    # Second pass: merge any overlapping cluster bounding boxes (handles huge-span bridges cleanly)
    groups: dict[int, list[list[float]]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(rects[i])

    cluster_items: list[tuple[list[float], int]] = [(bbox_union(boxes), len(boxes)) for boxes in groups.values()]
    changed = True
    while changed and len(cluster_items) > 1:
        changed = False
        merged_clusters: list[tuple[list[float], int]] = []
        used_c = [False] * len(cluster_items)
        for i in range(len(cluster_items)):
            if used_c[i]:
                continue
            cur_box, cur_cnt = cluster_items[i]
            used_c[i] = True
            for j in range(i + 1, len(cluster_items)):
                if used_c[j]:
                    continue
                b2, cnt2 = cluster_items[j]
                if (
                    cur_box[0] - pad <= b2[2]
                    and b2[0] - pad <= cur_box[2]
                    and cur_box[1] - pad <= b2[3]
                    and b2[1] - pad <= cur_box[3]
                ):
                    cur_box = bbox_union([cur_box, b2])
                    cur_cnt += cnt2
                    used_c[j] = True
                    changed = True
            merged_clusters.append((cur_box, cur_cnt))
        cluster_items = merged_clusters

    regions: list[dict[str, Any]] = []
    for idx, (u, cnt) in enumerate(cluster_items, 1):
        uw, uh = u[2] - u[0], u[3] - u[1]
        # Must be big enough to be a genuine plot/diagram (at least 65pt x 40pt)
        if uw >= 65.0 and uh >= 40.0 and not any(box_containment(u, tb) >= 0.50 for tb in table_bboxes):
            regions.append({
                "id": f"p{page_number:04d}_vfig{idx:02d}",
                "page": page_number,
                "kind": "vector_figure_region",
                "bbox": u,
                "drawing_count": cnt,
                "caption_id": None,
            })
    return regions


def detect_footnotes(
    pages: Sequence[dict[str, Any]],
    body_size: float | None,
    page_rules: dict[int, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Detect bottom-of-page and bottom-of-column footnotes using separator rules, font size, and markers."""
    footnotes: list[dict[str, Any]] = []
    for page in pages:
        pno = int(page["page"])
        height = max(1.0, float(page["height"]))
        width = max(1.0, float(page["width"]))
        h_rules = [
            r for r in (page_rules or {}).get(pno, [])
            if r.get("orientation") == "horizontal"
            and height * 0.55 <= r["y"] <= height * 0.93
            and 25.0 <= r["width"] <= width * 0.55
        ]

        for block in page["blocks"]:
            if block["type"] != "text" or block.get("exclude_from_body") or block.get("in_table_id"):
                continue
            if block.get("role") in ("header", "footer", "table_footnote", "caption", "margin_watermark"):
                continue
            text = block.get("text", "").strip()
            if not text:
                continue
            cx, cy = box_center(block["bbox"])
            bx0, by0, bx1, by1 = [float(v) for v in block["bbox"]]
            sz = block.get("font_size")

            below_fn_rule = any(
                0.0 <= by0 - r["y"] <= 65.0 and min(bx1, r["bbox"][2] + 180.0) > max(bx0, r["bbox"][0] - 10.0)
                for r in h_rules
            )
            small_bottom = bool(sz and body_size and sz <= body_size * 0.86 and cy > height * 0.68)
            marker_bottom = bool(cy > height * 0.72 and FOOTNOTE_START_RE.match(text))

            if below_fn_rule or marker_bottom or (small_bottom and len(text) <= 450):
                block["role"] = "footnote"
                block["role_basis"] = (
                    "below_footnote_rule" if below_fn_rule else
                    "footnote_marker_bottom" if marker_bottom else
                    "small_bottom_page_text"
                )
                footnotes.append({
                    "id": f"{block['id']}_footnote",
                    "page": pno,
                    "block_id": block["id"],
                    "bbox": block["bbox"],
                    "text": block.get("rich_text") or text,
                    "basis": block["role_basis"],
                })
    return footnotes


def extract_front_matter(pages: Sequence[dict[str, Any]], body_size: float | None) -> dict[str, Any]:
    """Identify page-1 Title, Authors, Affiliations, Abstract, Keywords, DOI, and arXiv ID."""
    meta: dict[str, Any] = {
        "title": None,
        "title_block_ids": [],
        "authors": [],
        "author_block_ids": [],
        "affiliations": [],
        "affiliation_block_ids": [],
        "abstract": None,
        "abstract_block_ids": [],
        "keywords": [],
        "doi": None,
        "arxiv_id": None,
        "emails": [],
    }
    if not pages:
        return meta

    first_page = pages[0]
    pno = int(first_page["page"])
    width = max(1.0, float(first_page["width"]))
    height = max(1.0, float(first_page["height"]))

    # Extract DOI, arXiv ID, and emails from ALL blocks on first page (including headers/footers/watermarks)
    emails_seen: list[str] = []
    for blk in first_page["blocks"]:
        if blk.get("type") != "text":
            continue
        txt = blk.get("text", "")
        if not meta["doi"]:
            m = DOI_RE.search(txt)
            if m:
                meta["doi"] = m.group(1).rstrip(".,;)")
        if not meta["arxiv_id"]:
            m = ARXIV_RE.search(txt)
            if m:
                meta["arxiv_id"] = m.group(1)
        for em in EMAIL_RE.findall(txt):
            if em not in emails_seen:
                emails_seen.append(em)
    meta["emails"] = emails_seen

    if pno != 1:
        return meta

    eligible_p1 = sorted(
        [
            b for b in first_page["blocks"]
            if b.get("type") == "text"
            and not b.get("exclude_from_body")
            and not b.get("in_table_id")
            and b.get("role") not in ("footnote", "table_footnote")
            and b.get("text", "").strip()
        ],
        key=lambda b: (float(b["bbox"][1]), float(b["bbox"][0])),
    )
    if not eligible_p1:
        return meta

    # 1. Detect Title (largest prominent font in top 48% of page 1; supports multi-line titles!)
    # Exclude standard/numbered section headings & captions so title-less documents don't mislabel Section 1 as title.
    def _is_section_heading_text(txt: str) -> bool:
        flat = re.sub(r"\s+", " ", txt).strip()
        if COMMON_HEADING_RE.match(flat) or CAPTION_RE.match(flat) or APPENDIX_HEADING_RE.match(flat):
            return True
        if CHINESE_L1_RE.match(flat) or CHINESE_L2_RE.match(flat) or ROMAN_HEADING_RE.match(flat):
            return True
        m_ar = ARABIC_HEADING_RE.match(flat)
        if m_ar and len(flat.split()) <= 10 and not AFFILIATION_HINT_RE.search(flat):
            return True
        return False

    top_candidates = [
        b for b in eligible_p1
        if box_center(b["bbox"])[1] < height * 0.48
        and len(b["text"].strip()) <= 260
        and not _is_section_heading_text(b["text"])
        and not re.match(r"^\s*(?:algorithm|算法)\s*\d+", b["text"], re.I)
    ]
    title_blocks: list[dict[str, Any]] = []
    sized_top = [b for b in top_candidates if b.get("font_size") is not None]
    if sized_top and body_size:
        max_sz = max(float(b["font_size"]) for b in sized_top)
        if max_sz >= body_size * 1.18:
            # Take top-most block at max_sz (within 5%), plus contiguous following lines of same size
            lead = next(b for b in sized_top if float(b["font_size"]) >= max_sz * 0.95)
            title_blocks.append(lead)
            for nxt in sized_top:
                if nxt["id"] == lead["id"]:
                    continue
                if float(nxt["bbox"][1]) >= float(title_blocks[-1]["bbox"][1]) and float(nxt["bbox"][1]) - float(title_blocks[-1]["bbox"][3]) <= max_sz * 1.9:
                    if float(nxt["font_size"]) >= max_sz * 0.94 and not COMMON_HEADING_RE.match(nxt["text"].strip()):
                        title_blocks.append(nxt)
    elif top_candidates:
        # Poppler fallback: first prominent non-heading block in top 28%
        for cand in top_candidates:
            if box_center(cand["bbox"])[1] < height * 0.28 and len(cand["text"].strip()) >= 12:
                title_blocks.append(cand)
                break

    title_y_end = 0.0
    if title_blocks:
        for tb in title_blocks:
            tb["role"] = "title"
            tb["heading_level"] = 0
            tb["role_basis"] = "page1_prominent_title"
            title_y_end = max(title_y_end, float(tb["bbox"][3]))
        meta["title"] = " ".join(tb["text"].replace("\n", " ").strip() for tb in title_blocks)
        meta["title_block_ids"] = [tb["id"] for tb in title_blocks]

    # 2. Identify Abstract / First Section boundary so Authors & Affiliations stay strictly in front-matter
    front_end_y = height * 0.58
    for blk in eligible_p1:
        if blk.get("role") == "title":
            continue
        txt = blk["text"].strip()
        by0 = float(blk["bbox"][1])
        if by0 < title_y_end - 2.0:
            continue
        if (
            COMMON_HEADING_RE.match(txt)
            or RUNIN_ABSTRACT_RE.match(txt)
            or (ARABIC_HEADING_RE.match(txt) and not AFFILIATION_HINT_RE.search(txt) and len(txt.split()) <= 8)
            or ROMAN_HEADING_RE.match(txt)
        ):
            front_end_y = min(front_end_y, by0)
            break

    # 3. Tag Authors and Affiliations between Title and Abstract/Section 1
    if title_blocks:
        between = [
            b for b in eligible_p1
            if b.get("role") != "title"
            and title_y_end - 2.0 <= float(b["bbox"][1]) < front_end_y - 1.0
        ]
        for blk in between:
            txt = blk["text"].strip()
            rich = (blk.get("rich_text") or txt).strip()
            if KEYWORDS_RE.match(txt):
                continue
            if AFFILIATION_HINT_RE.search(txt):
                blk["role"] = "affiliation"
                blk["role_basis"] = "front_matter_affiliation"
                meta["affiliations"].append(rich)
                meta["affiliation_block_ids"].append(blk["id"])
            elif len(txt) <= 300 and not txt.endswith("."):
                blk["role"] = "authors"
                blk["role_basis"] = "front_matter_authors"
                meta["authors"].append(rich)
                meta["author_block_ids"].append(blk["id"])

    # 4. Detect Keywords and Run-in Abstract on page 1
    for blk in eligible_p1:
        txt = blk["text"].strip()
        rich = (blk.get("rich_text") or txt).strip()
        m_kw = KEYWORDS_RE.match(txt)
        if m_kw:
            blk["role"] = "keywords"
            blk["role_basis"] = "keywords_prefix"
            raw_kws = re.split(r"[;；,，·•]", m_kw.group(1).replace("\n", " "))
            meta["keywords"] = [k.strip(" .") for k in raw_kws if k.strip(" .")]
            continue
        m_abs = RUNIN_ABSTRACT_RE.match(rich)
        if m_abs and not meta["abstract"]:
            blk["role"] = "abstract"
            blk["role_basis"] = "runin_abstract_prefix"
            meta["abstract"] = m_abs.group(1).strip()
            meta["abstract_block_ids"].append(blk["id"])

    return meta


def _split_leading_heading_lines(pages: Sequence[dict[str, Any]], body_size: float | None) -> None:
    """Split a standalone leading heading line merged with body prose inside the same block (common in Poppler or tight spacing)."""
    for page in pages:
        new_blocks: list[dict[str, Any]] = []
        for blk in page["blocks"]:
            if (
                blk.get("type") != "text"
                or blk.get("exclude_from_body")
                or blk.get("in_table_id")
                or blk.get("role") in ("title", "authors", "affiliation", "keywords", "abstract", "footnote", "table_footnote", "caption", "margin_watermark")
            ):
                new_blocks.append(blk)
                continue
            lines = blk.get("lines") or []
            if len(lines) < 2:
                new_blocks.append(blk)
                continue
            first_txt = lines[0].get("text", "").strip()
            rest_txt = "\n".join(ln.get("text", "") for ln in lines[1:]).strip()
            if not first_txt or not rest_txt or len(first_txt) > 100 or len(first_txt.split()) > 12:
                new_blocks.append(blk)
                continue
            is_clear_heading = bool(
                COMMON_HEADING_RE.match(first_txt)
                or CHINESE_L1_RE.match(first_txt)
                or CHINESE_L2_RE.match(first_txt)
                or ROMAN_HEADING_RE.match(first_txt)
                or APPENDIX_HEADING_RE.match(first_txt)
                or (
                    ARABIC_HEADING_RE.match(first_txt)
                    and not first_txt.endswith((".", ";", ","))
                    and not MEASUREMENT_UNIT_RE.match(first_txt)
                    and not AFFILIATION_HINT_RE.search(first_txt)
                )
            )
            if is_clear_heading and len(rest_txt) >= 12:
                h_blk = dict(blk)
                h_blk["id"] = f"{blk['id']}_h"
                h_blk["lines"] = [lines[0]]
                h_blk["bbox"] = bbox_round(lines[0]["bbox"])
                h_blk["text"] = lines[0]["text"]
                h_blk["rich_text"] = lines[0].get("rich_text", lines[0]["text"])
                h_blk["character_count"] = nonempty_count(h_blk["text"])
                h_sizes = [float(s["size"]) for s in lines[0].get("spans", []) if s.get("size") is not None]
                if h_sizes:
                    h_blk["font_size"] = statistics.median(h_sizes)
                b_blk = dict(blk)
                b_blk["lines"] = lines[1:]
                b_blk["bbox"] = bbox_union([ln["bbox"] for ln in lines[1:]])
                b_blk["text"] = "\n".join(ln["text"] for ln in lines[1:])
                b_blk["rich_text"] = "\n".join(ln.get("rich_text", ln["text"]) for ln in lines[1:])
                b_blk["character_count"] = nonempty_count(b_blk["text"])
                new_blocks.extend([h_blk, b_blk])
            else:
                new_blocks.append(blk)
        page["blocks"] = new_blocks


def classify_captions_and_headings(
    pages: Sequence[dict[str, Any]],
    body_size: float | None,
    vector_figures_by_page: dict[int, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Classify captions, figures, and headings (with font-tier level clustering and false-positive guards)."""
    _split_leading_heading_lines(pages, body_size)
    figures: list[dict[str, Any]] = []
    unnumbered_font_headings: list[dict[str, Any]] = []

    for page in pages:
        pno = int(page["page"])
        # Register embedded raster images + vector figure regions
        for blk in page["blocks"]:
            if blk["type"] == "image":
                figures.append({
                    "id": blk["id"],
                    "page": pno,
                    "kind": "embedded_image",
                    "bbox": blk["bbox"],
                    "caption_id": None,
                })
        for vf in (vector_figures_by_page or {}).get(pno, []):
            figures.append(dict(vf))

        for blk in page["blocks"]:
            if blk["type"] != "text" or blk.get("exclude_from_body") or blk.get("in_table_id"):
                continue
            if blk.get("role") in ("title", "authors", "affiliation", "keywords", "abstract", "footnote", "table_footnote", "margin_watermark"):
                continue
            text = blk["text"].strip()
            if not text:
                continue

            # Captions first
            m_cap = CAPTION_RE.match(text)
            if m_cap:
                blk["role"] = "caption"
                blk["role_basis"] = "caption_prefix"
                prefix = m_cap.group(1).lower()
                cap_kind = "table" if any(k in prefix for k in ("table", "tab", "表")) else "figure"
                figures.append({
                    "id": f"{blk['id']}_caption",
                    "page": pno,
                    "kind": "caption",
                    "caption_kind": cap_kind,
                    "label": f"{m_cap.group(1).strip()} {m_cap.group(2).strip()}",
                    "number": m_cap.group(2).strip(),
                    "bbox": blk["bbox"],
                    "text": blk.get("rich_text") or blk["text"],
                    "source_block_id": blk["id"],
                })
                continue

            flat = re.sub(r"\s+", " ", text).strip()
            word_count = len(flat.split())
            line_count = len(blk.get("lines", []))
            sz = blk.get("font_size")
            is_bold = bool(blk.get("bold_fraction_based"))
            prominent_font = bool(sz and body_size and (sz >= body_size * 1.12 or (is_bold and sz >= body_size * 1.02)))

            # Guard against long prose, measurements, affiliations, or sentences
            if len(flat) > 150 or line_count > 3:
                continue
            if MEASUREMENT_UNIT_RE.match(flat):
                continue

            # 1. Exact standard section heading
            if COMMON_HEADING_RE.match(flat):
                blk["role"] = "heading"
                blk["heading_level"] = 1
                blk["role_basis"] = "standard_section_name"
                continue

            # 2. Chinese L1 / L2 headings
            if CHINESE_L1_RE.match(flat) and len(flat) <= 45 and not flat.endswith(("。", "，", "；")):
                blk["role"] = "heading"
                blk["heading_level"] = 1
                blk["role_basis"] = "chinese_l1_heading"
                continue
            if CHINESE_L2_RE.match(flat) and len(flat) <= 45 and not flat.endswith(("。", "，", "；")):
                blk["role"] = "heading"
                blk["heading_level"] = 2
                blk["role_basis"] = "chinese_l2_heading"
                continue

            # 3. Appendix heading
            if APPENDIX_HEADING_RE.match(flat) and word_count <= 14 and not flat.endswith((".", ";", ",")):
                blk["role"] = "heading"
                blk["heading_level"] = 1
                blk["role_basis"] = "appendix_heading"
                continue

            # 4. Roman numeral heading (IEEE: "I. INTRODUCTION")
            if ROMAN_HEADING_RE.match(flat) and word_count <= 12 and not flat.endswith((".", ";", ",")):
                blk["role"] = "heading"
                blk["heading_level"] = 1
                blk["role_basis"] = "roman_numbered_heading"
                continue

            # 5. Arabic decimal heading ("1. Introduction", "2.1 Hyperparameters")
            m_num = ARABIC_HEADING_RE.match(flat)
            if m_num and word_count <= 15 and not flat.endswith((".", ";", ",")) and not AFFILIATION_HINT_RE.search(flat):
                num_prefix = m_num.group(1)
                first_num = int(num_prefix.split(".")[0])
                # Reject 4-digit years (1900-2099) or huge numbers (> 50)
                if 1 <= first_num <= 50:
                    # If font metrics exist and font is SMALLER than body without bold, reject (likely footnote/ref)
                    if sz and body_size and sz < body_size * 0.94 and not is_bold:
                        pass
                    else:
                        blk["role"] = "heading"
                        blk["heading_level"] = min(4, num_prefix.count(".") + 1)
                        blk["role_basis"] = "arabic_numbered_heading"
                        continue

            # 6. Lettered subheading ("A. Dataset", "A.1 Proof") when bold/prominent
            m_let = LETTER_SUBHEADING_RE.match(flat)
            if m_let and word_count <= 12 and not flat.endswith((".", ";", ",")) and (prominent_font or is_bold or sz is None):
                prefix = m_let.group(1)
                blk["role"] = "heading"
                blk["heading_level"] = 2 if "." in prefix[:-1] else 2
                blk["role_basis"] = "letter_subheading"
                continue

            # 7. Unnumbered prominent font heading
            if (
                sz and body_size
                and ((sz >= body_size * 1.14 and word_count <= 16) or (is_bold and sz >= body_size * 1.04 and word_count <= 10))
                and not flat.endswith((".", ";", ",", "?", "!"))
                and not AFFILIATION_HINT_RE.search(flat)
            ):
                blk["role"] = "heading"
                blk["heading_level"] = 1  # refined by font-tier below
                blk["role_basis"] = "font_prominence_heading"
                unnumbered_font_headings.append(blk)

        # Pair figure captions with nearest embedded image OR vector figure region
        page_visuals = [
            f for f in figures
            if f["page"] == pno and f["kind"] in ("embedded_image", "vector_figure_region")
        ]
        page_fig_captions = [
            f for f in figures
            if f["page"] == pno and f["kind"] == "caption" and f.get("caption_kind") != "table"
        ]
        for cap in page_fig_captions:
            if not page_visuals:
                continue
            cc = box_center(cap["bbox"])
            nearest = min(
                page_visuals,
                key=lambda vis: abs(box_center(vis["bbox"])[0] - cc[0]) * 0.6
                + min(abs(vis["bbox"][1] - cap["bbox"][3]), abs(cap["bbox"][1] - vis["bbox"][3])),
            )
            cap["nearest_image_id"] = nearest["id"]
            if nearest.get("caption_id") is None:
                nearest["caption_id"] = cap["id"]

    # Font-tier clustering for unnumbered font headings
    if unnumbered_font_headings:
        distinct_sizes = sorted(
            {round(float(b["font_size"]), 1) for b in unnumbered_font_headings if b.get("font_size")},
            reverse=True,
        )
        # Cluster sizes within 0.6pt into tiers
        tiers: list[float] = []
        for sz in distinct_sizes:
            if not tiers or tiers[-1] - sz >= 0.7:
                tiers.append(sz)
        for blk in unnumbered_font_headings:
            sz = round(float(blk["font_size"]), 1)
            level = min(range(len(tiers)), key=lambda i: abs(tiers[i] - sz)) + 1
            blk["heading_level"] = min(4, level)

    return figures


def build_sections_and_references(
    pages: Sequence[dict[str, Any]],
    metadata: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Assign section paths in final reading order, capture standalone Abstract body, and segment References."""
    sections: list[dict[str, Any]] = []
    current_path: list[str] = []
    in_abstract = False
    in_references = False
    ref_blocks: list[tuple[int, dict[str, Any]]] = []

    for page in pages:
        pno = int(page["page"])
        block_by_id = {b["id"]: b for b in page["blocks"]}
        for bid in page.get("reading_order", []):
            blk = block_by_id[bid]
            role = blk.get("role")

            if role == "heading":
                title_clean = re.sub(r"\s+", " ", blk["text"]).strip()
                # If already inside References, don't let numbered reference entries look like headings!
                if in_references and not POST_REF_SECTION_RE.match(title_clean) and not COMMON_HEADING_RE.match(title_clean):
                    blk["role"] = "reference"
                    blk["role_basis"] = "within_detected_reference_section"
                    blk["section_path"] = current_path.copy()
                    ref_blocks.append((pno, blk))
                    continue

                level = max(1, int(blk.get("heading_level", 1)))
                current_path = current_path[: level - 1] + [title_clean]
                in_abstract = bool(re.match(r"^(?:abstract|摘要)$", title_clean, re.I))
                if REF_SECTION_RE.search(title_clean):
                    in_references = True
                elif POST_REF_SECTION_RE.match(title_clean):
                    in_references = False

                sections.append({
                    "id": f"{blk['id']}_section",
                    "page": pno,
                    "source_block_id": blk["id"],
                    "title": title_clean,
                    "level": level,
                    "path": current_path.copy(),
                    "bbox": blk["bbox"],
                    "role_basis": blk.get("role_basis"),
                    "verification": "heading_candidate",
                })
                blk["section_path"] = current_path.copy()
                continue

            blk["section_path"] = current_path.copy()
            if in_abstract and role == "body" and not blk.get("in_table_id"):
                blk["role"] = "abstract"
                blk["role_basis"] = "within_abstract_section"
                txt = (blk.get("clean_text") or blk.get("rich_text") or blk["text"]).strip()
                if txt:
                    metadata["abstract"] = (metadata["abstract"] + "\n" + txt).strip() if metadata["abstract"] else txt
                    metadata["abstract_block_ids"].append(blk["id"])
            elif in_references and role == "body" and not blk.get("in_table_id"):
                blk["role"] = "reference"
                blk["role_basis"] = "within_detected_reference_section"
                ref_blocks.append((pno, blk))

    references = _segment_references(ref_blocks)
    return sections, references


def _segment_references(ref_blocks: Sequence[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Segment reference section lines into individual numbered or hanging-indent bibliography entries."""
    if not ref_blocks:
        return []

    flat_lines: list[tuple[int, str, dict[str, Any]]] = []
    for pno, blk in ref_blocks:
        for ln in blk.get("lines", []):
            if str(ln.get("text", "")).strip():
                flat_lines.append((pno, blk["id"], ln))
    if not flat_lines:
        return []

    numbered_hits = sum(1 for _, _, ln in flat_lines if REF_NUMBERED_RE.match(ln["text"]))
    use_numbered = numbered_hits >= max(2, len(ref_blocks) // 2)

    # For hanging-indent author-year bibliographies, compute column-local x0 baseline
    x0s = [float(ln["bbox"][0]) for _, _, ln in flat_lines]
    min_x0 = min(x0s) if x0s else 0.0

    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        full_text = " ".join(current["_texts"]).strip()
        doi_m = DOI_RE.search(full_text)
        url_m = URL_RE.search(full_text)
        entries.append({
            "index": len(entries) + 1,
            "label": current["label"],
            "pages": list(dict.fromkeys(current["pages"])),
            "block_ids": list(dict.fromkeys(current["block_ids"])),
            "line_ids": current["line_ids"],
            "text": full_text,
            "doi": doi_m.group(1).rstrip(".,;)") if doi_m else None,
            "url": url_m.group(0).rstrip(".,;)") if url_m else None,
        })
        current = None

    for pno, bid, ln in flat_lines:
        txt = ln["text"].strip()
        m_num = REF_NUMBERED_RE.match(txt)
        start_new = False
        label: str | None = None
        if use_numbered:
            if m_num:
                start_new = True
                label = m_num.group(1) or m_num.group(2) or m_num.group(3)
        else:
            # Hanging indent or new block start
            if current is None or float(ln["bbox"][0]) <= min_x0 + 3.5 and current["block_ids"][-1] != bid:
                start_new = True

        if start_new or current is None:
            flush()
            current = {
                "label": label,
                "pages": [pno],
                "block_ids": [bid],
                "line_ids": [ln["id"]],
                "_texts": [txt],
            }
        else:
            current["pages"].append(pno)
            current["block_ids"].append(bid)
            current["line_ids"].append(ln["id"])
            current["_texts"].append(txt)

    flush()
    return entries
