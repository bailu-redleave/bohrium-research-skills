#!/usr/bin/env python3
"""Bidirectional atomic manuscript citation-style converter ('convert-style').

Converts BOTH in-text citations AND the synchronized reference list in a single deterministic pass:
- Sequential Numeric ([1], [1,3], <sup>[1]</sup>, $^{[1]}$) <-> Author-Year (apa7, gbt7714-ay)
- Author-Year ((Smith et al., 2020), Smith (2020), 张伟等（2024）) <-> Sequential Numeric (gbt7714, ieee, vancouver)
- Keyed ([@key], \\cite{key}, [[cite:key]]) -> Numeric (gbt7714, ieee, vancouver) or Author-Year (apa7, gbt7714-ay)

Never fabricates missing metadata and leaves ambiguous/unmatched citations intact while logging them clearly.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .common import CitationToolError, authors_compatible, parse_author_name, read_text
from .formatter import compute_year_suffixes, format_inline_author_year, format_library
from .manuscript import (
    NUMERIC_CITATION_RE,
    audit_manuscript,
    expand_numeric_group,
    find_reference_sections,
    mask_lines_for_scanning,
    mask_tex_non_numeric_brackets,
)
from .renumber import compress_numbers

NUMERIC_STYLES = {"gbt7714", "ieee", "vancouver"}
AUTHOR_YEAR_STYLES = {"apa7", "gbt7714-ay"}


def _resolve_ay_item_to_record(
    item: Dict[str, str],
    records: Sequence[Dict[str, object]],
    existing_suffixes: Dict[str, str],
) -> Tuple[Optional[Dict[str, object]], str]:
    raw_a = re.sub(r"\s*(?:et\s+al\.?|等)$", "", str(item["author_raw"]), flags=re.I).strip()
    first_part = re.split(r"\s+(?:&|and)\s+|[和与、]", raw_a)[0].strip()
    parsed_a = parse_author_name(first_part)
    yr = str(item["year"])
    sfx = str(item.get("year_suffix") or "").casefold()

    cands: List[Dict[str, object]] = []
    for rec in records:
        if str(rec.get("year") or "") != yr:
            continue
        r_authors = rec.get("authors") or []
        if not r_authors:
            continue
        ok, _ = authors_compatible(parsed_a, r_authors[0])
        if ok:
            cands.append(rec)
    if not cands:
        return None, "unmatched"
    if len(cands) == 1:
        return cands[0], "unique"
    if sfx:
        matched_sfx = [r for r in cands if existing_suffixes.get(str(r["source_id"]), "") == sfx]
        if len(matched_sfx) == 1:
            return matched_sfx[0], "unique_by_suffix"
    return None, "ambiguous"


def convert_manuscript_style(
    source: Path,
    output: Path,
    target_style: str,
    records: Sequence[Dict[str, object]] = (),
    markup: str = "markdown",
    min_run: int = 3,
    dash: str = "-",
) -> Dict[str, object]:
    """Convert both in-text citations and the reference section to target_style atomically."""
    if source.suffix.lower() == ".docx":
        raise CitationToolError("convert-style currently operates on plain-text/Markdown/TeX/HTML manuscripts; convert DOCX to Markdown or edit via Office tools.")
    if source.resolve() == output.resolve():
        raise CitationToolError("Refusing in-place manuscript overwrite; choose a new --output path.")
    if output.exists():
        raise CitationToolError(f"Refusing to overwrite existing manuscript: {output}")
    if target_style not in (NUMERIC_STYLES | AUTHOR_YEAR_STYLES):
        raise CitationToolError(f"Unsupported target style for convert-style: {target_style}")

    text = read_text(source)
    trailing_newline = "\n" if text.endswith("\n") else ""
    lines = text.splitlines()
    is_tex = source.suffix.lower() in {".tex", ".ltx"}
    masked = mask_lines_for_scanning(lines, is_tex=is_tex)
    sections = find_reference_sections(lines, masked)
    if len(sections) > 1:
        raise CitationToolError(f"Detected {len(sections)} reference sections; scope before style conversion.")

    audit = audit_manuscript(source, records)
    ms_ref_records: List[Dict[str, object]] = list(audit.get("manuscript_reference_records") or [])
    ref_matches = {str(m["label"]): m for m in (audit.get("reference_library_matches") or [])}
    lib_by_sid = {str(r["source_id"]): r for r in records}
    lib_by_key = {str(r["key"]): r for r in records}

    # Determine dominant source citation mode
    num_hits = list(audit.get("numeric_citations") or [])
    key_hits = [h for h in (audit.get("keyed_citations") or []) if not h.get("is_nocite_all")]
    ay_hits = list(audit.get("author_year_citations") or [])

    if num_hits and len(num_hits) >= max(len(key_hits), len(ay_hits)):
        source_mode = "numeric"
    elif key_hits and len(key_hits) >= len(ay_hits):
        source_mode = "keyed"
    elif ay_hits:
        source_mode = "author_year"
    else:
        raise CitationToolError("No convertible numeric, keyed, or author-year citations detected in manuscript.")

    # Build lookup from source token -> canonical bibliographic record
    label_to_rec: Dict[str, Dict[str, object]] = {}
    if source_mode == "numeric":
        ms_by_lbl = {str(e["label"]): e["parsed_record"] for e in (sections[0]["entries"] if sections else []) if "parsed_record" in e}
        for lbl, ms_rec in ms_by_lbl.items():
            rm = ref_matches.get(lbl, {})
            c_sids = rm.get("candidate_source_ids") or []
            if rm.get("identity_status") == "unique" and c_sids and str(c_sids[0]) in lib_by_sid:
                label_to_rec[lbl] = lib_by_sid[str(c_sids[0])]
            else:
                label_to_rec[lbl] = ms_rec

    ay_pool = list(records) if records else ms_ref_records
    ay_pool_suffixes = compute_year_suffixes(ay_pool)

    # Pass 1: Discover all cited records in first-appearance order & validate bindings
    cited_records_order: List[Dict[str, object]] = []
    seen_sids: set[str] = set()
    unmatched: List[Dict[str, object]] = []

    def _register_rec(rec: Dict[str, object]) -> None:
        sid = str(rec["source_id"])
        if sid not in seen_sids:
            seen_sids.add(sid)
            cited_records_order.append(rec)

    resolved_hits_by_line: Dict[int, List[Tuple[int, int, str, List[Dict[str, object]], str]]] = {}

    if source_mode == "numeric":
        for h in num_hits:
            recs_for_hit: List[Dict[str, object]] = []
            ok_all = True
            for lbl in h["labels"]:
                rec = label_to_rec.get(str(lbl))
                if rec is None:
                    ok_all = False
                    unmatched.append({"locator": h["locator"], "raw": h["raw"], "label": lbl, "reason": "dangling_numeric_label"})
                else:
                    recs_for_hit.append(rec)
                    _register_rec(rec)
            if ok_all and recs_for_hit:
                resolved_hits_by_line.setdefault(int(h["line_index"]), []).append(
                    (int(h["char_start"]), int(h["char_end"]), str(h["raw"]), recs_for_hit, "parenthetical")
                )
    elif source_mode == "keyed":
        for h in key_hits:
            recs_for_hit = []
            ok_all = True
            for k in h["keys"]:
                rec = lib_by_key.get(str(k))
                if rec is None:
                    ok_all = False
                    unmatched.append({"locator": h["locator"], "raw": h["raw"], "key": k, "reason": "missing_bibliography_key"})
                else:
                    recs_for_hit.append(rec)
                    _register_rec(rec)
            if ok_all and recs_for_hit:
                form = "narrative" if str(h.get("style", "")).endswith(("citet", "textcite")) else "parenthetical"
                resolved_hits_by_line.setdefault(int(h["line_index"]), []).append(
                    (int(h["char_start"]), int(h["char_end"]), str(h["raw"]), recs_for_hit, form)
                )
    else:  # author_year
        for h in ay_hits:
            recs_for_hit = []
            ok_all = True
            for item in h["items"]:
                rec, status = _resolve_ay_item_to_record(item, ay_pool, ay_pool_suffixes)
                if rec is None:
                    ok_all = False
                    unmatched.append({
                        "locator": h["locator"],
                        "raw": h["raw"],
                        "item": item,
                        "reason": f"author_year_{status}",
                    })
                else:
                    recs_for_hit.append(rec)
                    _register_rec(rec)
            if ok_all and recs_for_hit:
                resolved_hits_by_line.setdefault(int(h["line_index"]), []).append(
                    (int(h["char_start"]), int(h["char_end"]), str(h["raw"]), recs_for_hit, str(h.get("form") or "parenthetical"))
                )

    if not cited_records_order:
        raise CitationToolError("Could not bind any in-text citations to bibliographic records; supply --library or fix dangling citations.")

    # Format synchronized target reference list (computes alphabetical order + 2020a/b suffixes for author-year styles)
    if target_style in NUMERIC_STYLES:
        order_keys = [str(r["source_id"]) for r in cited_records_order]
        fmt_res = format_library(cited_records_order, target_style, order_keys=order_keys, markup=markup)
        sid_to_num = {str(r["source_id"]): idx for idx, r in enumerate(fmt_res["ordered_records"], 1)}
        suffixes: Dict[str, str] = {}
    else:
        fmt_res = format_library(cited_records_order, target_style, markup=markup)
        sid_to_num = {}
        suffixes = dict(fmt_res["year_disambiguation_suffixes"])

    # Pass 2: Rewrite body lines atomically (right-to-left per line)
    changes: List[Dict[str, object]] = []
    sec_range = (int(sections[0]["start"]), int(sections[0]["end"])) if sections else (-1, -1)
    updated_lines = list(lines)

    for line_idx, hits in sorted(resolved_hits_by_line.items()):
        if sec_range[0] <= line_idx < sec_range[1]:
            continue
        line = updated_lines[line_idx]
        for cs, ce, raw_tok, hit_recs, form in sorted(hits, key=lambda x: x[0], reverse=True):
            if target_style in NUMERIC_STYLES:
                nums = sorted({sid_to_num[str(r["source_id"])] for r in hit_recs})
                comp = compress_numbers(nums, min_run=min_run, dash=dash)
                if form == "narrative" and source_mode == "author_year":
                    # "Smith et al. (2020)" -> "Smith et al. [1]"
                    author_prefix = re.sub(r"\s*[(\（][^()\（\）]+[)\）]\s*$", "", raw_tok).strip()
                    replacement = f"{author_prefix} [{comp}]"
                else:
                    replacement = f"[{comp}]"
            else:
                # Author-year target (apa7 or gbt7714-ay)
                if form == "narrative" and len(hit_recs) == 1:
                    r0 = hit_recs[0]
                    replacement = format_inline_author_year(
                        r0, style=target_style, year_suffix=suffixes.get(str(r0["source_id"]), ""), narrative=True
                    )
                else:
                    # Deduplicate records & sort alphabetically inside parenthetical multi-citation (APA 7th rule)
                    uniq_recs = list({str(r["source_id"]): r for r in hit_recs}.values())
                    if target_style == "apa7":
                        uniq_recs.sort(key=lambda r: (str(r.get("first_author") or ""), str(r.get("year") or "")))
                    frags = [
                        format_inline_author_year(
                            r, style=target_style, year_suffix=suffixes.get(str(r["source_id"]), ""), narrative=False
                        )
                        for r in uniq_recs
                    ]
                    replacement = "(" + "; ".join(frags) + ")"
            if replacement != raw_tok:
                line = line[:cs] + replacement + line[ce:]
                changes.append({
                    "locator": f"{source}:line {line_idx + 1}",
                    "action": "convert_style",
                    "before": raw_tok,
                    "after": replacement,
                    "reason": f"Converted citation from {source_mode} to {target_style}.",
                })
        updated_lines[line_idx] = line

    # Pass 3: Replace existing reference section or append new one cleanly
    rendered_refs = str(fmt_res["rendered"]).rstrip("\n").splitlines()
    if sections:
        sec = sections[0]
        s_start, s_end = int(sec["start"]), int(sec["end"])
        heading_line = lines[s_start]
        # Preserve trailing blank lines before any following section (e.g., Appendix)
        tail_blanks: List[str] = []
        k = s_end - 1
        while k > s_start and not lines[k].strip():
            tail_blanks.append(lines[k])
            k -= 1
        rebuilt_section = [heading_line, ""] + rendered_refs + tail_blanks
        final_lines = updated_lines[:s_start] + rebuilt_section + updated_lines[s_end:]
    else:
        heading = "## 参考文献" if target_style.startswith("gbt7714") else "## References"
        final_lines = updated_lines + ["", heading, ""] + rendered_refs

    changes.append({
        "locator": f"{source}:reference_section",
        "action": "rebuild_reference_list",
        "before": f"{len(ms_ref_records)} original entries",
        "after": f"{len(fmt_res['ordered_records'])} entries formatted in {target_style}",
        "reason": f"Synchronized reference list to {target_style} ({markup} markup).",
    })

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(final_lines) + trailing_newline, encoding="utf-8", newline="\n")

    return {
        "source": str(source),
        "output": str(output),
        "source_mode": source_mode,
        "target_style": target_style,
        "markup": markup,
        "converted_reference_count": len(fmt_res["ordered_records"]),
        "year_disambiguation_suffixes": suffixes,
        "unmatched_or_ambiguous_count": len(unmatched),
        "unmatched_or_ambiguous": unmatched,
        "records_with_missing_core_fields": fmt_res["records_with_missing_core_fields"],
        "change_count": len(changes),
        "changes": changes,
    }
