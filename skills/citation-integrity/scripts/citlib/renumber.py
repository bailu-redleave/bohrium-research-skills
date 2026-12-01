#!/usr/bin/env python3
"""Atomic bidirectional citation & reference-list renumbering ('编得顺').

Supports:
- Markdown / TXT / HTML numeric citations: [1], ［1］, 【1】, <sup>[1]</sup>, <sup>1</sup>, ^[1]^, $^{[1]}$
- LaTeX (.tex/.ltx) numeric citations, \\bibitem reordering, and \\cite key merges (--key-merge)
- Native XML-preserving DOCX (.docx) across document.xml, tables, footnotes.xml, endnotes.xml
  with split-run awareness and formatting/style/superscript preservation!
- Atomic simultaneous label remapping (zero [1]->[2]->[3] chain corruption)
- Verified duplicate merging in one pass (--merge-label 3=2)
- Configurable range compression (3+ consecutive, 2+, or none) and dash style (- or –)
"""

from __future__ import annotations

import copy
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

from .common import CitationToolError, read_text
from .manuscript import (
    BIBITEM_RE,
    NUMERIC_CITATION_RE,
    REFERENCE_ENTRY_RE,
    expand_numeric_group,
    find_reference_sections,
    heading_info,
    is_reference_heading,
    mask_lines_for_scanning,
    mask_tex_non_numeric_brackets,
    read_docx_manuscript,
)

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = f"{{{_W_NS}}}"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def compress_numbers(values: Sequence[int], min_run: int = 3, dash: str = "-") -> str:
    ordered = sorted(dict.fromkeys(values))
    if not ordered:
        return ""
    if min_run <= 0:
        return ",".join(str(v) for v in ordered)
    pieces: List[str] = []
    i = 0
    n = len(ordered)
    while i < n:
        end = i
        while end + 1 < n and ordered[end + 1] == ordered[end] + 1:
            end += 1
        length = end - i + 1
        if length >= min_run:
            pieces.append(f"{ordered[i]}{dash}{ordered[end]}")
        else:
            pieces.extend(str(ordered[k]) for k in range(i, end + 1))
        i = end + 1
    return ",".join(pieces)


def _format_citation_like(raw_token: str, compressed: str) -> str:
    """Preserve the original wrapper style (<sup>, ^[]^, $^{[]}$, fullwidth, Chinese brackets)."""
    low = raw_token.casefold()
    if low.startswith("<sup>") and low.endswith("</sup>"):
        inner = raw_token[5:-6].strip()
        if inner.startswith("[") and inner.endswith("]"):
            return f"<sup>[{compressed}]</sup>"
        if inner.startswith("［") and inner.endswith("］"):
            return f"<sup>［{compressed}］</sup>"
        return f"<sup>{compressed}</sup>"
    if raw_token.startswith("^[") and raw_token.endswith("]^"):
        return f"^[{compressed}]^"
    if raw_token.startswith("$^{[") and raw_token.endswith("]}$"):
        return f"$^{{[{compressed}]}}$"
    if raw_token.startswith("［") and raw_token.endswith("］"):
        return f"［{compressed}］"
    if raw_token.startswith("【") and raw_token.endswith("】"):
        return f"【{compressed}】"
    return f"[{compressed}]"


def _rewrite_entry_prefix(first_line: str, new_label: str) -> str:
    m = REFERENCE_ENTRY_RE.match(first_line)
    if not m:
        return first_line
    lead = m.group(1) or ""
    space = m.group(10) or " "
    rest = m.group(11) or ""
    if m.group(3) is not None:
        marker = f"[{new_label}]"
    elif m.group(4) is not None:
        marker = f"［{new_label}］"
    elif m.group(5) is not None:
        marker = f"【{new_label}】"
    elif m.group(6) is not None:
        marker = f"({new_label})"
    elif m.group(7) is not None:
        marker = f"（{new_label}）"
    else:
        punct = m.group(9) or "."
        marker = f"{new_label}{punct}"
    return f"{lead}{marker}{space}{rest}"


def _build_label_mapping(
    cited_order: Sequence[str],
    reference_labels: Sequence[str],
    uncited: str,
    approved_merges: Dict[str, str],
) -> Tuple[List[str], Dict[str, str], List[str]]:
    if len(set(reference_labels)) != len(reference_labels):
        raise CitationToolError("Duplicate reference-list numbers must be resolved before renumbering.")
    for dup, keeper in approved_merges.items():
        if dup not in reference_labels or keeper not in reference_labels:
            raise CitationToolError(f"Merge label {dup}={keeper} does not exist in reference list.")
        if keeper in approved_merges or dup == keeper:
            raise CitationToolError("Merge targets must be final retained labels (no chains or self-merges).")

    dangling = sorted(set(cited_order) - set(reference_labels), key=int)
    if dangling:
        raise CitationToolError(f"Dangling numeric citations missing from reference list: {', '.join(dangling)}")

    canonical_order = list(dict.fromkeys(approved_merges.get(lbl, lbl) for lbl in cited_order))
    uncited_labels = [
        lbl for lbl in reference_labels
        if lbl not in canonical_order and lbl not in approved_merges
    ]
    if uncited_labels and uncited == "error":
        raise CitationToolError(
            "Uncited reference entries: "
            + ", ".join(uncited_labels)
            + "; resolve them or pass --uncited keep or --uncited drop."
        )
    order = list(canonical_order)
    if uncited == "keep":
        order.extend(uncited_labels)
    mapping = {old: str(idx) for idx, old in enumerate(order, 1)}
    for dup, keeper in approved_merges.items():
        if keeper in mapping:
            mapping[dup] = mapping[keeper]
    return order, mapping, uncited_labels


# ---------- Plain-text (MD / TXT / HTML / TeX) Renumbering ----------

def renumber_text_manuscript(
    source: Path,
    output: Path,
    uncited: str = "error",
    approved_merges: Optional[Dict[str, str]] = None,
    min_run: int = 3,
    dash: str = "-",
) -> Dict[str, object]:
    text = read_text(source)
    trailing_newline = "\n" if text.endswith("\n") else ""
    lines = text.splitlines()
    is_tex = source.suffix.lower() in {".tex", ".ltx"}
    masked = mask_lines_for_scanning(lines, is_tex=is_tex)
    sections = find_reference_sections(lines, masked)
    if not sections:
        raise CitationToolError("No reference section found; cannot synchronize citations and reference list.")
    if len(sections) > 1:
        raise CitationToolError(
            f"Detected {len(sections)} reference sections; refusing unsafe global renumbering until scoped."
        )
    section = sections[0]
    entries = [e for e in section["entries"] if e["kind"] == "numeric"]
    if not entries:
        raise CitationToolError("No numbered reference entries found in the reference section.")

    sec_start, sec_end = int(section["start"]), int(section["end"])
    cited_order: List[str] = []
    for idx, line in enumerate(lines):
        if sec_start <= idx < sec_end:
            continue
        searchable = masked[idx]
        if is_tex or "\\" in searchable:
            searchable = mask_tex_non_numeric_brackets(searchable)
        for m in NUMERIC_CITATION_RE.finditer(searchable):
            grp = next((g for g in m.groups() if g is not None), "")
            if not grp:
                continue
            labels = expand_numeric_group(grp)
            if len(labels) == 1 and int(labels[0]) >= 1900:
                continue
            for lbl in labels:
                if lbl not in cited_order:
                    cited_order.append(lbl)

    if not cited_order:
        raise CitationToolError("No numeric in-text citations found to renumber.")

    ref_labels = [str(e["label"]) for e in entries]
    merges = dict(approved_merges or {})
    order, mapping, uncited_labels = _build_label_mapping(cited_order, ref_labels, uncited, merges)

    changes: List[Dict[str, object]] = []
    new_body_lines: List[str] = []
    for idx, line in enumerate(lines):
        if sec_start <= idx < sec_end:
            continue
        searchable = masked[idx]
        if is_tex or "\\" in searchable:
            searchable = mask_tex_non_numeric_brackets(searchable)
        pieces: List[str] = []
        last = 0
        line_changed = False
        for m in NUMERIC_CITATION_RE.finditer(searchable):
            grp = next((g for g in m.groups() if g is not None), "")
            if not grp:
                continue
            labels = expand_numeric_group(grp)
            if len(labels) == 1 and int(labels[0]) >= 1900:
                continue
            mapped_ints = sorted({int(mapping[lbl]) for lbl in labels})
            raw_tok = line[m.start() : m.end()]
            replacement = _format_citation_like(raw_tok, compress_numbers(mapped_ints, min_run=min_run, dash=dash))
            pieces.append(line[last : m.start()])
            pieces.append(replacement)
            last = m.end()
            if replacement != raw_tok:
                line_changed = True
                changes.append({
                    "locator": f"{source}:line {idx + 1}",
                    "action": "renumber",
                    "before": raw_tok,
                    "after": replacement,
                    "reason": "Synchronized sequential numeric citation by first appearance.",
                })
        pieces.append(line[last:])
        new_body_lines.append("".join(pieces) if line_changed else line)

    entry_by_label = {str(e["label"]): e for e in entries}
    prefix_lines = lines[sec_start : int(entries[0]["block_start"])]
    # Detect whether entries originally had blank lines between them, and preserve trailing blank lines separately!
    inter_blank = False
    if len(entries) >= 2:
        first_blk = lines[int(entries[0]["block_start"]) : int(entries[0]["block_end"])]
        inter_blank = bool(first_blk and not first_blk[-1].strip())
    last_blk_full = lines[int(entries[-1]["block_start"]) : int(entries[-1]["block_end"])]
    trailing_blanks: List[str] = []
    idx_tail = len(last_blk_full) - 1
    while idx_tail >= 0 and not last_blk_full[idx_tail].strip():
        trailing_blanks.append(last_blk_full[idx_tail])
        idx_tail -= 1

    rebuilt_ref_lines = list(prefix_lines)
    for pos_idx, old_lbl in enumerate(order):
        entry = entry_by_label[old_lbl]
        raw_blk = list(lines[int(entry["block_start"]) : int(entry["block_end"])])
        # Strip trailing blank lines from individual block so moving last entry never drags blank lines into middle
        while len(raw_blk) > 1 and not raw_blk[-1].strip():
            raw_blk.pop()
        new_first = _rewrite_entry_prefix(raw_blk[0], mapping[old_lbl])
        if new_first != raw_blk[0]:
            changes.append({
                "locator": f"{source}:line {int(entry['block_start']) + 1}",
                "action": "renumber_reference_entry",
                "before": raw_blk[0][:120],
                "after": new_first[:120],
                "reason": f"Reordered and renumbered reference [{old_lbl}] -> [{mapping[old_lbl]}].",
            })
        rebuilt_ref_lines.append(new_first)
        rebuilt_ref_lines.extend(raw_blk[1:])
        if inter_blank and pos_idx < len(order) - 1:
            rebuilt_ref_lines.append("")
    rebuilt_ref_lines.extend(trailing_blanks)
    rebuilt_ref_lines.extend(lines[int(entries[-1]["block_end"]) : sec_end])

    final_lines = new_body_lines[:sec_start] + rebuilt_ref_lines + new_body_lines[sec_start:]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(final_lines) + trailing_newline, encoding="utf-8", newline="\n")

    return {
        "mode": "plain-text",
        "source": str(source),
        "output": str(output),
        "uncited_action": uncited,
        "mapping": [
            {
                "old_label": old,
                "new_label": mapping[old],
                "merged_into": merges.get(old),
                "reference": str(entry_by_label[old]["text"]).splitlines()[0],
            }
            for old in [*order, *(lbl for lbl in merges if lbl in mapping)]
        ],
        "dropped_uncited_labels": uncited_labels if uncited == "drop" else [],
        "approved_merges": merges,
        "change_count": len(changes),
        "changes": changes,
        "note": "Simultaneous atomic mapping applied across body, captions, appendices, and reference list.",
    }


# ---------- LaTeX Key Merge & \bibitem Reorder ----------

def sync_tex_keys(
    source: Path,
    output: Path,
    key_merges: Dict[str, str],
    reorder_bibitems: bool = True,
) -> Dict[str, object]:
    """Merge duplicate LaTeX/Pandoc citation keys and optionally reorder \\bibitem blocks by first appearance."""
    text = read_text(source)
    trailing_newline = "\n" if text.endswith("\n") else ""
    lines = text.splitlines()
    masked = mask_lines_for_scanning(lines, is_tex=True)
    sections = find_reference_sections(lines, masked)
    bib_sec = next((s for s in sections if any(e["kind"] == "bibitem" for e in s["entries"])), None)

    changes: List[Dict[str, object]] = []
    multi_cite_re = re.compile(
        r"(\\(?:cites|parencites|textcites|autocites|footcites|supercites|smartcites)\*?(?:\s*\([^)]*\))*)((?:\s*(?:\[[^\]]*\])*\s*\{[^}]+\})+)"
    )
    cite_group_re = re.compile(r"(\\(?:nocite|cite[A-Za-z]*|parencite|textcite|autocite|footcite|supercite|smartcite|fullcite)\*?(?:\s*\[[^\]]*\])*\s*\{)([^}]+)(\})")
    pandoc_key_re = re.compile(r"(?<![\w@])@([\w][\w:.#$/%&+?<>~\-]*)")

    first_seen_keys: List[str] = []
    updated_lines: List[str] = []
    sec_range = (int(bib_sec["start"]), int(bib_sec["end"])) if bib_sec else (-1, -1)

    for idx, line in enumerate(lines):
        if sec_range[0] <= idx < sec_range[1]:
            updated_lines.append(line)
            continue
        if not masked[idx].strip():
            updated_lines.append(line)
            continue

        def _rewrite_key_list(raw_group: str) -> str:
            raw_keys = [k.strip() for k in raw_group.split(",") if k.strip()]
            new_keys: List[str] = []
            for k in raw_keys:
                mapped = key_merges.get(k, k)
                if mapped not in new_keys:
                    new_keys.append(mapped)
                if mapped != "*" and mapped not in first_seen_keys:
                    first_seen_keys.append(mapped)
            return ",".join(new_keys)

        def _repl_multi(m: re.Match[str]) -> str:
            head, tail = m.group(1), m.group(2)
            new_tail = re.sub(r"\{([^}]+)\}", lambda gm: "{" + _rewrite_key_list(gm.group(1)) + "}", tail)
            new_full = head + new_tail
            if new_full != m.group(0):
                changes.append({
                    "locator": f"{source}:line {idx + 1}",
                    "action": "merge_citation_key",
                    "before": m.group(0),
                    "after": new_full,
                    "reason": "Unified duplicate BibLaTeX multi-cite key to canonical work key.",
                })
            return new_full

        def _repl_tex(m: re.Match[str]) -> str:
            new_inner = _rewrite_key_list(m.group(2))
            if new_inner != m.group(2).strip():
                changes.append({
                    "locator": f"{source}:line {idx + 1}",
                    "action": "merge_citation_key",
                    "before": m.group(0),
                    "after": m.group(1) + new_inner + m.group(3),
                    "reason": "Unified duplicate citation key to canonical work key.",
                })
            return m.group(1) + new_inner + m.group(3)

        new_line = multi_cite_re.sub(_repl_multi, line)
        new_line = cite_group_re.sub(_repl_tex, new_line)
        if key_merges and "@" in new_line:
            def _repl_pandoc(m: re.Match[str]) -> str:
                k = m.group(1)
                mapped = key_merges.get(k, k)
                if mapped != k:
                    changes.append({
                        "locator": f"{source}:line {idx + 1}",
                        "action": "merge_citation_key",
                        "before": f"@{k}",
                        "after": f"@{mapped}",
                        "reason": "Unified duplicate Pandoc citation key.",
                    })
                return f"@{mapped}"
            new_line = pandoc_key_re.sub(_repl_pandoc, new_line)
        updated_lines.append(new_line)

    reordered_keys: List[str] = []
    if bib_sec and reorder_bibitems:
        entries = [e for e in bib_sec["entries"] if e["kind"] == "bibitem"]
        by_key = {str(e["label"]): e for e in entries}
        kept_order = [k for k in first_seen_keys if k in by_key and k not in key_merges]
        for e in entries:
            k = str(e["label"])
            if k not in kept_order and k not in key_merges:
                kept_order.append(k)
        reordered_keys = kept_order
        s_start, s_end = int(bib_sec["start"]), int(bib_sec["end"])
        prefix = updated_lines[s_start : int(entries[0]["block_start"])]
        rebuilt = list(prefix)
        for k in kept_order:
            e = by_key[k]
            rebuilt.extend(updated_lines[int(e["block_start"]) : int(e["block_end"])])
        rebuilt.extend(updated_lines[int(entries[-1]["block_end"]) : s_end])
        updated_lines = updated_lines[:s_start] + rebuilt + updated_lines[s_end:]

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(updated_lines) + trailing_newline, encoding="utf-8", newline="\n")
    return {
        "mode": "tex-key-sync",
        "source": str(source),
        "output": str(output),
        "key_merges": key_merges,
        "reordered_bibitems": reordered_keys,
        "change_count": len(changes),
        "changes": changes,
    }


# ---------- Native XML-Preserving DOCX Renumbering (split-run safe!) ----------

def _paragraph_text_and_t_nodes(p_elem: ET.Element) -> Tuple[str, List[Tuple[ET.Element, int, int]]]:
    """Collect all <w:t> elements inside a paragraph (excluding complex Word field runs) with char spans."""
    spans: List[Tuple[ET.Element, int, int]] = []
    pieces: List[str] = []
    pos = 0
    in_field = False
    for child in p_elem.iter():
        if child.tag == _W + "fldChar":
            ftype = child.attrib.get(_W + "fldCharType", "")
            if ftype == "begin":
                in_field = True
            elif ftype == "end":
                in_field = False
        elif child.tag == _W + "t" and not in_field:
            txt = child.text or ""
            if txt:
                spans.append((child, pos, pos + len(txt)))
                pieces.append(txt)
                pos += len(txt)
    return "".join(pieces), spans


def _replace_spans_in_paragraph(
    p_elem: ET.Element,
    replacements: Sequence[Tuple[int, int, str]],
) -> None:
    """Apply character-range replacements across possibly split <w:t> nodes while preserving run formatting."""
    if not replacements:
        return
    # Apply from right to left so character indices remain valid!
    for start, end, new_text in sorted(replacements, key=lambda r: r[0], reverse=True):
        _, spans = _paragraph_text_and_t_nodes(p_elem)
        first_written = False
        for t_node, s, e in spans:
            if e <= start or s >= end:
                continue
            txt = t_node.text or ""
            local_s = max(0, start - s)
            local_e = min(len(txt), end - s)
            if not first_written:
                updated = txt[:local_s] + new_text + txt[local_e:]
                first_written = True
            else:
                updated = txt[:local_s] + txt[local_e:]
            t_node.text = updated
            if updated and (updated[0].isspace() or updated[-1].isspace()):
                t_node.set(_XML_SPACE, "preserve")


_BARE_SUP_UNIT_GUARD = re.compile(r"(?:\d|cm|mm|nm|km|kg|mg|m|s|K|mol|Hz|Pa|eV|Ca|Mg|Na|Fe|Cu|Zn|Al|Cl|O|H|N|S|\^)$")
_BARE_SUP_NUM_RE = re.compile(r"^[1-9][0-9]*(?:\s*[,，;；、\-–—]\s*[1-9][0-9]*)*$")


def _iter_docx_bare_superscript_runs(p_elem: ET.Element, valid_ref_set: set) -> List[Tuple[ET.Element, str, List[str]]]:
    """Return bare superscript runs (no brackets) whose numeric labels exist in valid_ref_set and pass unit/ion guard."""
    found: List[Tuple[ET.Element, str, List[str]]] = []
    preceding = ""
    in_field = False
    for child in p_elem.iter():
        if child.tag == _W + "fldChar":
            ftype = child.attrib.get(_W + "fldCharType", "")
            if ftype == "begin":
                in_field = True
            elif ftype == "end":
                in_field = False
            continue
        if child.tag != _W + "r" or in_field:
            continue
        rpr = child.find(_W + "rPr")
        is_sup = False
        if rpr is not None:
            va = rpr.find(_W + "vertAlign")
            if va is not None and va.attrib.get(_W + "val") == "superscript":
                is_sup = True
        t_nodes = child.findall(_W + "t")
        run_txt = "".join(t.text or "" for t in t_nodes)
        if is_sup and run_txt.strip() and len(t_nodes) == 1:
            st = run_txt.strip()
            if _BARE_SUP_NUM_RE.fullmatch(st) and not _BARE_SUP_UNIT_GUARD.search(preceding.rstrip()):
                try:
                    labels = expand_numeric_group(st)
                except CitationToolError:
                    labels = []
                if labels and all(lbl in valid_ref_set for lbl in labels):
                    found.append((t_nodes[0], run_txt, labels))
        preceding += run_txt
    return found


def renumber_docx_manuscript(
    source: Path,
    output: Path,
    uncited: str = "error",
    approved_merges: Optional[Dict[str, str]] = None,
    min_run: int = 3,
    dash: str = "-",
    bare_superscript: bool = False,
) -> Dict[str, object]:
    """Atomically renumber numeric citations and reorder reference paragraphs inside a DOCX archive."""
    _, _, meta = read_docx_manuscript(source)
    if meta.get("has_word_citation_fields"):
        raise CitationToolError(
            "DOCX contains dynamic Word/Zotero/EndNote citation fields (CITATION/ADDIN). "
            "Use the native citation plugin or unlink fields explicitly before XML numeric renumbering."
        )

    ET.register_namespace("w", _W_NS)
    with zipfile.ZipFile(source, "r") as zin:
        doc_xml = zin.read("word/document.xml")
        part_names = set(zin.namelist())
        extra_xmls = {
            name: zin.read(name)
            for name in ("word/footnotes.xml", "word/endnotes.xml")
            if name in part_names
        }

    doc_root = ET.fromstring(doc_xml)
    body = doc_root.find(_W + "body")
    if body is None:
        raise CitationToolError(f"{source}: DOCX has no w:body element.")

    # Locate top-level reference section in w:body direct children
    body_children = list(body)
    ref_heading_idx: Optional[int] = None
    ref_end_idx = len(body_children)
    for idx, elem in enumerate(body_children):
        if elem.tag != _W + "p":
            continue
        p_txt, _ = _paragraph_text_and_t_nodes(elem)
        info = heading_info(p_txt.strip())
        if info and is_reference_heading(info[1]):
            ref_heading_idx = idx
            break
    if ref_heading_idx is None:
        raise CitationToolError("No reference heading found in DOCX word/document.xml.")

    # Collect numbered reference paragraphs inside reference section (stop at next non-ref heading)
    ref_entries: List[Tuple[int, str, ET.Element, str]] = []  # (body_idx, label, p_elem, text)
    for idx in range(ref_heading_idx + 1, len(body_children)):
        elem = body_children[idx]
        if elem.tag != _W + "p":
            if ref_entries:
                ref_end_idx = idx
                break
            continue
        p_txt, _ = _paragraph_text_and_t_nodes(elem)
        stripped = p_txt.strip()
        if not stripped:
            continue
        m = REFERENCE_ENTRY_RE.match(stripped)
        if m:
            raw_lbl = next(g for g in (m.group(3), m.group(4), m.group(5), m.group(6), m.group(7), m.group(8)) if g is not None)
            lbl = str(int(raw_lbl.translate(str.maketrans("０１２３４５６７８９", "0123456789"))))
            ref_entries.append((idx, lbl, elem, stripped))
        elif ref_entries and heading_info(stripped) is not None:
            ref_end_idx = idx
            break

    if not ref_entries:
        raise CitationToolError("No numbered reference paragraphs found under DOCX reference heading.")

    ref_elem_ids = {id(e[2]) for e in ref_entries}
    ref_elem_ids.add(id(body_children[ref_heading_idx]))

    # Scan all non-reference paragraphs across document.xml (including tables!), footnotes.xml, endnotes.xml
    extra_roots = {name: ET.fromstring(data) for name, data in extra_xmls.items()}
    cited_order: List[str] = []
    valid_ref_set = {e[1] for e in ref_entries}

    def _scan_root(root: ET.Element, skip_ids: set) -> None:
        for p in root.iter(_W + "p"):
            if id(p) in skip_ids:
                continue
            p_txt, _ = _paragraph_text_and_t_nodes(p)
            for m in NUMERIC_CITATION_RE.finditer(p_txt):
                grp = next((g for g in m.groups() if g is not None), "")
                if not grp:
                    continue
                labels = expand_numeric_group(grp)
                if len(labels) == 1 and int(labels[0]) >= 1900:
                    continue
                for lbl in labels:
                    if lbl not in cited_order:
                        cited_order.append(lbl)
            if bare_superscript:
                for _, _, labels in _iter_docx_bare_superscript_runs(p, valid_ref_set):
                    for lbl in labels:
                        if lbl not in cited_order:
                            cited_order.append(lbl)

    _scan_root(doc_root, ref_elem_ids)
    for r in extra_roots.values():
        _scan_root(r, set())

    if not cited_order:
        raise CitationToolError("No numeric citations found in DOCX body/tables/footnotes.")

    ref_labels = [e[1] for e in ref_entries]
    merges = dict(approved_merges or {})
    order, mapping, uncited_labels = _build_label_mapping(cited_order, ref_labels, uncited, merges)

    # Apply atomic replacements across document.xml, footnotes.xml, endnotes.xml
    changes: List[Dict[str, object]] = []

    def _rewrite_root(root: ET.Element, label_prefix: str, skip_ids: set) -> None:
        for p_idx, p in enumerate(root.iter(_W + "p"), 1):
            if id(p) in skip_ids:
                continue
            p_txt, _ = _paragraph_text_and_t_nodes(p)
            repls: List[Tuple[int, int, str]] = []
            for m in NUMERIC_CITATION_RE.finditer(p_txt):
                grp = next((g for g in m.groups() if g is not None), "")
                if not grp:
                    continue
                labels = expand_numeric_group(grp)
                if len(labels) == 1 and int(labels[0]) >= 1900:
                    continue
                mapped_ints = sorted({int(mapping[lbl]) for lbl in labels})
                raw_tok = p_txt[m.start() : m.end()]
                new_tok = _format_citation_like(raw_tok, compress_numbers(mapped_ints, min_run=min_run, dash=dash))
                if new_tok != raw_tok:
                    repls.append((m.start(), m.end(), new_tok))
                    changes.append({
                        "locator": f"{source}:{label_prefix} paragraph {p_idx}",
                        "action": "renumber",
                        "before": raw_tok,
                        "after": new_tok,
                        "reason": "Synchronized DOCX numeric citation by first appearance.",
                    })
            if repls:
                _replace_spans_in_paragraph(p, repls)
            if bare_superscript:
                for t_node, raw_txt, labels in _iter_docx_bare_superscript_runs(p, valid_ref_set):
                    mapped_ints = sorted({int(mapping[lbl]) for lbl in labels})
                    new_core = compress_numbers(mapped_ints, min_run=min_run, dash=dash)
                    lead_ws = raw_txt[: len(raw_txt) - len(raw_txt.lstrip())]
                    trail_ws = raw_txt[len(raw_txt.rstrip()) :]
                    new_full = f"{lead_ws}{new_core}{trail_ws}"
                    if new_full != raw_txt:
                        t_node.text = new_full
                        if lead_ws or trail_ws:
                            t_node.set(_XML_SPACE, "preserve")
                        changes.append({
                            "locator": f"{source}:{label_prefix} paragraph {p_idx}",
                            "action": "renumber_bare_superscript",
                            "before": raw_txt.strip(),
                            "after": new_core,
                            "reason": "Synchronized DOCX bare superscript numeric citation.",
                        })

    _rewrite_root(doc_root, "document.xml", ref_elem_ids)
    for part_name, r in extra_roots.items():
        _rewrite_root(r, part_name.split("/")[-1], set())

    # Reorder reference paragraphs in w:body while preserving exact XML formatting & styles!
    entry_by_label = {lbl: (b_idx, elem, txt) for b_idx, lbl, elem, txt in ref_entries}
    first_ref_pos = ref_entries[0][0]
    # Remove all old ref paragraphs from w:body
    for _, _, elem, _ in ref_entries:
        body.remove(elem)
    # Re-insert retained reference paragraphs in new order with updated leading numeric marker
    insert_pos = first_ref_pos
    for old_lbl in order:
        _, orig_elem, orig_txt = entry_by_label[old_lbl]
        p_copy = copy.deepcopy(orig_elem)
        p_txt, _ = _paragraph_text_and_t_nodes(p_copy)
        m = REFERENCE_ENTRY_RE.match(p_txt)
        if m:
            # Replace only the label token span [m.start(2):m.end(2)] so all run styles remain intact!
            new_lbl = mapping[old_lbl]
            if m.group(3) is not None:
                new_marker = f"[{new_lbl}]"
            elif m.group(4) is not None:
                new_marker = f"［{new_lbl}］"
            elif m.group(5) is not None:
                new_marker = f"【{new_lbl}】"
            elif m.group(6) is not None:
                new_marker = f"({new_lbl})"
            elif m.group(7) is not None:
                new_marker = f"（{new_lbl}）"
            else:
                new_marker = f"{new_lbl}{m.group(9) or '.'}"
            if new_marker != m.group(2):
                _replace_spans_in_paragraph(p_copy, [(m.start(2), m.end(2), new_marker)])
                changes.append({
                    "locator": f"{source}:document.xml reference [{old_lbl}]",
                    "action": "renumber_reference_entry",
                    "before": m.group(2),
                    "after": new_marker,
                    "reason": f"Reordered DOCX reference paragraph [{old_lbl}] -> [{new_lbl}].",
                })
        body.insert(insert_pos, p_copy)
        insert_pos += 1

    # Write new DOCX preserving all untouched archive parts byte-for-byte
    output.parent.mkdir(parents=True, exist_ok=True)
    updated_parts: Dict[str, bytes] = {
        "word/document.xml": ET.tostring(doc_root, encoding="utf-8", xml_declaration=True),
    }
    for part_name, r in extra_roots.items():
        updated_parts[part_name] = ET.tostring(r, encoding="utf-8", xml_declaration=True)

    with zipfile.ZipFile(source, "r") as zin, zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename in updated_parts:
                zout.writestr(item, updated_parts[item.filename])
            else:
                zout.writestr(item, zin.read(item.filename))

    return {
        "mode": "docx-xml",
        "source": str(source),
        "output": str(output),
        "uncited_action": uncited,
        "mapping": [
            {
                "old_label": old,
                "new_label": mapping[old],
                "merged_into": merges.get(old),
                "reference": entry_by_label[old][2][:180],
            }
            for old in [*order, *(lbl for lbl in merges if lbl in mapping)]
        ],
        "dropped_uncited_labels": uncited_labels if uncited == "drop" else [],
        "approved_merges": merges,
        "change_count": len(changes),
        "changes": changes,
        "note": "Atomic XML-preserving DOCX renumbering completed across document, tables, footnotes, and endnotes.",
    }


def renumber_manuscript(
    source: Path,
    output: Path,
    uncited: str = "error",
    approved_merges: Optional[Dict[str, str]] = None,
    min_run: int = 3,
    dash: str = "-",
    bare_superscript: bool = False,
) -> Dict[str, object]:
    if source.resolve() == output.resolve():
        raise CitationToolError("Refusing in-place manuscript overwrite; choose a new --output path.")
    if output.exists():
        raise CitationToolError(f"Refusing to overwrite existing manuscript: {output}")
    if source.suffix.lower() == ".docx":
        return renumber_docx_manuscript(
            source, output, uncited=uncited, approved_merges=approved_merges,
            min_run=min_run, dash=dash, bare_superscript=bare_superscript,
        )
    return renumber_text_manuscript(source, output, uncited=uncited, approved_merges=approved_merges, min_run=min_run, dash=dash)
