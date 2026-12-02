#!/usr/bin/env python3
"""Unified publication-grade paper exporter: structured_paper.json and clean_paper.md.

Builds a clean, reading-ordered, paragraph-merged representation of the parsed PDF
(de-hyphenated across line, column, and page breaks) with explicit structure coverage
and unified tables/formulas/figures/references, without altering raw document.json.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from pdf_utils import SCHEMA_VERSION, VERSION, is_cjk
from table_engine import render_single_table_markdown


def _dehyphenate_block_lines(block: dict[str, Any]) -> str:
    """Join lines inside a block into clean paragraph prose, preferring rich_text when scripts exist."""
    lines = block.get("lines") or []
    use_rich = bool(block.get("has_scripts") or block.get("glyph_risk") == "symbol_font_decoded")
    out = ""
    for ln in lines:
        txt = str(ln.get("rich_text") if use_rich else ln.get("text", "")).strip()
        if not txt:
            continue
        txt = txt.replace("\u00ad", "")
        if not out:
            out = txt
            continue
        if out.endswith("-") and not out.endswith("--") and txt[:1].islower():
            out = out[:-1] + txt
        elif is_cjk(out[-1:]) and is_cjk(txt[:1]):
            out += txt
        else:
            out += " " + txt
    return out


def _join_continued_blocks(blocks: Sequence[dict[str, Any]]) -> str:
    """Merge a chain of blocks linked via continuations into one unbroken paragraph."""
    out = ""
    for blk in blocks:
        piece = _dehyphenate_block_lines(blk)
        if not piece:
            continue
        if not out:
            out = piece
            continue
        if out.endswith("-") and not out.endswith("--") and piece[:1].islower():
            out = out[:-1] + piece
        elif is_cjk(out[-1:]) and is_cjk(piece[:1]):
            out += piece
        else:
            out += " " + piece
    return out


def _build_section_buckets_and_paragraphs(
    pages: Sequence[dict[str, Any]],
    sections: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Walk pages in reading order, merge continued paragraphs, and group into section buckets."""
    # Map block_id -> (page_number, block_dict) in exact document reading order
    ordered_entries: list[tuple[int, dict[str, Any]]] = []
    block_lookup: dict[str, tuple[int, dict[str, Any]]] = {}
    for page in pages:
        pno = int(page["page"])
        bmap = {b["id"]: b for b in page.get("blocks", [])}
        for bid in page.get("reading_order", []):
            blk = bmap.get(bid)
            if blk is not None:
                ordered_entries.append((pno, blk))
                block_lookup[bid] = (pno, blk)

    sec_by_block = {s["source_block_id"]: s for s in sections}
    buckets: list[dict[str, Any]] = []
    front_bucket: dict[str, Any] = {
        "id": "front_matter",
        "title": "Front Matter & Unheaded Opening",
        "level": 0,
        "path": [],
        "pages": [],
        "paragraphs": [],
    }
    current_bucket = front_bucket
    consumed_continuation_ids: set[str] = set()
    para_counter = 0

    for pno, blk in ordered_entries:
        if blk.get("type") != "text" or blk.get("exclude_from_body"):
            continue
        bid = blk["id"]
        role = blk.get("role", "body")

        if bid in sec_by_block:
            sec = sec_by_block[bid]
            current_bucket = {
                "id": sec["id"],
                "title": sec["title"],
                "level": sec["level"],
                "path": list(sec["path"]),
                "pages": [pno],
                "paragraphs": [],
            }
            buckets.append(current_bucket)
            continue

        # Skip blocks strictly inside tables (they live cleanly in structured_paper["tables"])
        # and skip structural metadata/footnotes/captions/references captured in their own fields.
        if blk.get("in_table_id"):
            continue
        if role in ("title", "authors", "affiliation", "keywords", "caption", "footnote", "table_footnote", "reference"):
            continue
        if bid in consumed_continuation_ids:
            continue

        # Follow continuation chain if this block starts a cross-column/cross-page split paragraph
        chain_blocks = [blk]
        chain_pages = [pno]
        if role in ("body", "abstract"):
            cur = blk
            seen = {bid}
            while cur.get("continued_to_block_id"):
                nxt_id = cur["continued_to_block_id"]
                if nxt_id in seen or nxt_id not in block_lookup:
                    break
                nxt_pno, nxt_blk = block_lookup[nxt_id]
                if nxt_blk.get("in_table_id") or nxt_blk.get("role") not in ("body", "abstract"):
                    break
                seen.add(nxt_id)
                consumed_continuation_ids.add(nxt_id)
                chain_blocks.append(nxt_blk)
                if nxt_pno not in chain_pages:
                    chain_pages.append(nxt_pno)
                cur = nxt_blk

        merged_text = _join_continued_blocks(chain_blocks)
        if not merged_text:
            continue

        para_counter += 1
        line_ids = [ln["id"] for b in chain_blocks for ln in b.get("lines", []) if ln.get("id")]
        for cp in chain_pages:
            if cp not in current_bucket["pages"]:
                current_bucket["pages"].append(cp)

        current_bucket["paragraphs"].append({
            "paragraph_id": f"para_{para_counter:04d}",
            "pages": chain_pages,
            "block_ids": [b["id"] for b in chain_blocks],
            "line_ids": line_ids,
            "role": role,
            "text": merged_text,
            "is_continued_across_boundary": len(chain_blocks) > 1,
        })

    if front_bucket["paragraphs"]:
        buckets.insert(0, front_bucket)
    return buckets, para_counter


def _build_unified_tables(
    tables: Sequence[dict[str, Any]],
    logical_tables: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Combine standalone tables and cross-page merged logical tables into one clean list."""
    logical_by_root: dict[str, dict[str, Any]] = {}
    absorbed_segments: set[str] = set()
    for lt in logical_tables:
        segs = list(lt.get("segment_table_ids") or [])
        if segs:
            logical_by_root[segs[0]] = lt
            absorbed_segments.update(segs)

    table_by_id = {t["id"]: t for t in tables}
    unified: list[dict[str, Any]] = []

    for tbl in tables:
        tid = tbl["id"]
        if tid in absorbed_segments and tid not in logical_by_root:
            continue

        if tid in logical_by_root:
            lt = logical_by_root[tid]
            segs = [table_by_id[sid] for sid in lt["segment_table_ids"] if sid in table_by_id]
            merged_matrix = [r["values"] for r in lt.get("rows", [])]
            all_line_ids = list(dict.fromkeys(
                lid for r in lt.get("rows", []) for lid in (r.get("source_line_ids") or [])
            ))
            all_footnotes = [fn for seg in segs for fn in (seg.get("footnotes") or [])]
            headers = lt.get("column_headers") or tbl.get("column_headers") or []
            ncols = int(lt.get("column_count") or tbl.get("column_count") or 0)
            hdr_count = int(tbl.get("header_row_count") or 0)
            md_lines = render_single_table_markdown({
                "rows": merged_matrix,
                "column_headers": headers,
                "header_row_count": hdr_count,
            })
            unified.append({
                "id": lt["logical_id"],
                "table_number": lt.get("table_number") or tbl.get("table_number"),
                "caption": lt.get("caption") or tbl.get("caption"),
                "pages": list(lt.get("pages") or [tbl["page"]]),
                "cross_page_merged": True,
                "headers": headers,
                "row_count": len(merged_matrix),
                "column_count": ncols,
                "has_merged_cells": any(s.get("has_merged_cells") for s in segs),
                "rows": merged_matrix,
                "markdown": "\n".join(md_lines),
                "html": tbl.get("html"),
                "footnotes": all_footnotes,
                "source_table_ids": list(lt.get("segment_table_ids") or [tid]),
                "source_line_ids": all_line_ids,
                "verification": lt.get("verification") or tbl.get("verification"),
            })
        else:
            md_lines = render_single_table_markdown(tbl)
            unified.append({
                "id": tid,
                "table_number": tbl.get("table_number"),
                "caption": tbl.get("caption"),
                "pages": [int(tbl["page"])],
                "cross_page_merged": False,
                "headers": list(tbl.get("column_headers") or []),
                "row_count": int(tbl.get("row_count") or 0),
                "column_count": int(tbl.get("column_count") or 0),
                "has_merged_cells": bool(tbl.get("has_merged_cells")),
                "rows": tbl.get("rows") or [],
                "markdown": "\n".join(md_lines),
                "html": tbl.get("html"),
                "footnotes": list(tbl.get("footnotes") or []),
                "source_table_ids": [tid],
                "source_line_ids": list(tbl.get("source_line_ids") or []),
                "verification": tbl.get("verification"),
            })
    return unified


def build_structured_paper(
    document: dict[str, Any],
    sections: Sequence[dict[str, Any]],
    tables: Sequence[dict[str, Any]],
    logical_tables: Sequence[dict[str, Any]],
    formulas: Sequence[dict[str, Any]],
    figures: Sequence[dict[str, Any]],
    references: Sequence[dict[str, Any]],
    qc: dict[str, Any],
) -> dict[str, Any]:
    """Assemble the unified publication-grade structured_paper.json payload."""
    src = document.get("source") or {}
    meta = dict(document.get("paper_metadata") or {})
    pages = document.get("pages") or []

    section_buckets, para_count = _build_section_buckets_and_paragraphs(pages, sections)
    unified_tables = _build_unified_tables(tables, logical_tables)

    outline = [
        {
            "id": s["id"],
            "level": s["level"],
            "title": s["title"],
            "page": s["page"],
            "block_id": s["source_block_id"],
            "path": list(s["path"]),
        }
        for s in sections
    ]

    compact_formulas = [
        {
            "id": f["id"],
            "formula_type": f.get("formula_type", "display"),
            "equation_number": f.get("equation_number"),
            "page": f["page"],
            "raw_text": f.get("text"),
            "rich_text": f.get("rich_text"),
            "latex_candidate": f.get("latex_candidate"),
            "glyph_risk": f.get("glyph_risk", "clean"),
            "bbox": f.get("bbox"),
            "source_line_ids": list(f.get("source_line_ids") or ([f["source_line_id"]] if f.get("source_line_id") else [])),
        }
        for f in formulas
    ]

    fig_captions = [
        {
            "id": f["id"],
            "label": f.get("label"),
            "caption_kind": f.get("caption_kind"),
            "page": f["page"],
            "caption": f.get("text"),
            "bbox": f.get("bbox"),
            "nearest_image_id": f.get("nearest_image_id"),
            "source_block_id": f.get("source_block_id"),
        }
        for f in figures
        if f.get("kind") == "caption"
    ]
    visual_regions = [f for f in figures if f.get("kind") in ("embedded_image", "vector_figure_region")]

    headers_and_footers = [
        {
            "page": int(pg["page"]),
            "block_id": blk["id"],
            "role": blk.get("role"),
            "bbox": blk.get("bbox"),
            "text": blk.get("text"),
        }
        for pg in pages
        for blk in pg.get("blocks", [])
        if blk.get("exclude_from_body") and blk.get("type") == "text"
    ]

    coverage = {
        "has_title": bool(meta.get("title")),
        "has_authors": bool(meta.get("authors")),
        "has_affiliations": bool(meta.get("affiliations")),
        "has_abstract": bool(meta.get("abstract")),
        "has_keywords": bool(meta.get("keywords")),
        "has_doi_or_arxiv": bool(meta.get("doi") or meta.get("arxiv_id")),
        "sections_count": len(sections),
        "paragraphs_count": para_count,
        "tables_count": len(tables),
        "unified_tables_count": len(unified_tables),
        "cross_page_merged_tables_count": len(logical_tables),
        "formulas_count": len(compact_formulas),
        "visual_regions_count": len(visual_regions),
        "captions_count": len(fig_captions),
        "footnotes_count": len(document.get("footnotes") or []),
        "references_count": len(references),
        "headers_footers_count": len(headers_and_footers),
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "parser_version": VERSION,
        "source": {
            "file_name": src.get("file_name"),
            "sha256": src.get("sha256"),
            "backend": src.get("backend"),
            "backend_version": src.get("backend_version"),
            "pdf_page_count": src.get("pdf_page_count"),
            "pages_parsed": len(pages),
        },
        "metadata": meta,
        "structure_coverage": coverage,
        "outline": outline,
        "sections": section_buckets,
        "tables": unified_tables,
        "formulas": compact_formulas,
        "figures": fig_captions,
        "visual_regions": visual_regions,
        "footnotes": list(document.get("footnotes") or []),
        "references": list(references),
        "headers_and_footers": headers_and_footers,
        "quality_audit": {
            "status": qc.get("status"),
            "page_types": qc.get("page_types"),
            "warnings": qc.get("warnings"),
            "targeted_visual_review_targets": qc.get("targeted_visual_review_targets"),
        },
    }


def render_clean_paper_markdown(structured: dict[str, Any]) -> str:
    """Render clean, publication-ready academic Markdown with merged paragraphs and unified tables."""
    src = structured.get("source") or {}
    meta = structured.get("metadata") or {}
    lines = [
        f"# {meta.get('title') or src.get('file_name') or 'Untitled Paper'}",
        "",
        f"<!-- clean_paper | source: {src.get('file_name')} | sha256: {src.get('sha256')} | pages: {src.get('pages_parsed')} | status: {(structured.get('quality_audit') or {}).get('status')} -->",
        "",
    ]
    if meta.get("authors"):
        lines.append("**Authors:** " + " | ".join(meta["authors"]))
    if meta.get("affiliations"):
        lines.append("**Affiliations:** " + " | ".join(meta["affiliations"]))
    if meta.get("doi"):
        lines.append(f"**DOI:** `{meta['doi']}`")
    if meta.get("arxiv_id"):
        lines.append(f"**arXiv:** `{meta['arxiv_id']}`")
    if meta.get("keywords"):
        lines.append("**Keywords:** " + ", ".join(meta["keywords"]))
    if any(meta.get(k) for k in ("authors", "affiliations", "doi", "arxiv_id", "keywords")):
        lines.append("")

    for sec in structured.get("sections") or []:
        lvl = int(sec.get("level") or 1)
        if lvl == 0:
            lines.extend(["## Opening / Front Matter", ""])
        else:
            hashes = "#" * min(6, max(2, lvl + 1))
            p_start = sec["pages"][0] if sec.get("pages") else "?"
            lines.extend([f"{hashes} {sec['title']} <!-- p.{p_start} -->", ""])
        for para in sec.get("paragraphs") or []:
            p_tag = f"p.{para['pages'][0]}" if len(para["pages"]) == 1 else f"p.{para['pages'][0]}-{para['pages'][-1]}"
            b_tag = ",".join(para["block_ids"])
            lines.append(f"<!-- {para['paragraph_id']} | {p_tag} | {b_tag} -->")
            if para.get("role") == "formula":
                lines.append(f"> **[Formula]** `{para['text']}`")
            else:
                lines.append(para["text"])
            lines.append("")

    if structured.get("tables"):
        lines.extend(["## Tables (Unified & Cross-Page Merged)", ""])
        for tbl in structured["tables"]:
            p_desc = f"p.{tbl['pages'][0]}" if len(tbl["pages"]) == 1 else f"pp.{tbl['pages'][0]}–{tbl['pages'][-1]}"
            lines.append(f"### {tbl['id']} ({p_desc})")
            if tbl.get("caption"):
                lines.extend(["", f"**Caption:** {tbl['caption']}"])
            lines.extend(["", tbl["markdown"], ""])
            if tbl.get("footnotes"):
                for fn in tbl["footnotes"]:
                    lines.append(f"- *Table note:* {fn['text']}")
                lines.append("")

    if structured.get("formulas"):
        lines.extend(["## Formulas", ""])
        for eq in structured["formulas"]:
            num = f"({eq['equation_number']})" if eq.get("equation_number") else "(unnumbered)"
            lines.append(f"- **p.{eq['page']} {num}** `{eq['id']}` [{eq.get('glyph_risk')}]: `{eq.get('latex_candidate')}`")
        lines.append("")

    if structured.get("footnotes"):
        lines.extend(["## Footnotes", ""])
        for fn in structured["footnotes"]:
            lines.append(f"- **p.{fn['page']}** `{fn['block_id']}`: {fn['text']}")
        lines.append("")

    if structured.get("references"):
        lines.extend(["## References", ""])
        for ref in structured["references"]:
            p_str = ",".join(str(p) for p in ref.get("pages") or [])
            lines.append(f"- [p.{p_str}] {ref['text']}")
        lines.append("")

    return "\n".join(lines)
