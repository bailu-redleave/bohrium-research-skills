#!/usr/bin/env python3
"""Universal manuscript scanner, citation-slot extractor, reference-list binder, and placement diagnostician.

Supports: Markdown, TXT, HTML, LaTeX/BibLaTeX, and DOCX (document.xml + tables + footnotes + endnotes).
"""

from __future__ import annotations

import difflib
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple
from xml.etree import ElementTree as ET

from .common import (
    CitationToolError,
    alnum_norm,
    authors_compatible,
    contains_cjk,
    parse_author_name,
    read_text,
    title_tokens,
)
from .parsers import parse_reference_entry_text

# Fullwidth digits normalization table
_FW_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")

REFERENCE_HEADING_KEYWORDS = (
    "references", "reference", "bibliography", "reference list", "works cited",
    "references and notes", "literature cited", "参考文献", "引用文献", "主要参考文献",
)

# Reference list line starts: [1], ［1］, 【1】, 1., 1、, 1), (1), （1）, - [1], \bibitem{key}
REFERENCE_ENTRY_RE = re.compile(
    r"^(\s*(?:-\s+)?)("
    r"\[(\d+)\]|"
    r"［([0-9０-９]+)］|"
    r"【([0-9０-９]+)】|"
    r"\((\d+)\)|"
    r"（([0-9０-９]+)）|"
    r"(\d+)([.．、\)])"
    r")(\s*)(.*)$"
)
BIBITEM_RE = re.compile(r"^(\s*)\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}(\s*)(.*)$")

# Numeric citation patterns (group contents may contain fullwidth digits and CJK separators)
_NUM_SEP = r"(?:,|，|;|；|、|-|–|—|~)"
_NUM_BODY = r"\s*([1-9０-９][0-9０-９]*(?:\s*" + _NUM_SEP + r"\s*[1-9０-９][0-9０-９]*)*)\s*"

# Covers: <sup>[1,2]</sup>, <sup>1,2</sup>, ^[1,2]^, $^{[1,2]}$, [1,2], ［1,2］, 【1,2】
NUMERIC_CITATION_RE = re.compile(
    r"(?:"
    r"<sup>\s*(?:\[" + _NUM_BODY + r"\]|［" + _NUM_BODY + r"］|" + _NUM_BODY + r")\s*</sup>|"
    r"\^\[" + _NUM_BODY + r"\]\^|"
    r"\$\^\{\[" + _NUM_BODY + r"\]\}\$|"
    r"(?<![\\\[［^])(?:\[" + _NUM_BODY + r"\]|［" + _NUM_BODY + r"］|【" + _NUM_BODY + r"】)(?!\(|\[[^\d\]])"
    r")",
    flags=re.I,
)

# Single-command LaTeX/BibLaTeX citations & wiki-style [[cite:key]]
WIKI_CITE_RE = re.compile(r"\[\[cite:([A-Za-z0-9_.:-]+)\]\]")
SINGLE_TEX_CITE_RE = re.compile(
    r"\\(nocite|cite[A-Za-z]*|parencite|textcite|autocite|footcite|supercite|smartcite|fullcite|citeauthor|citeyear)\*?"
    r"((?:\s*\[[^\]]*\])*)\s*\{([^}]+)\}"
)
MULTI_TEX_CITE_RE = re.compile(
    r"\\(cites|parencites|textcites|autocites|footcites|supercites|smartcites)\*?"
    r"(?:\s*\([^)]*\))*"
    r"((?:\s*(?:\[[^\]]*\])*\s*\{[^}]+\})+)"
)
PANDOC_GROUP_RE = re.compile(r"(?<![\\\[])\[((?:[^\[\]\n]*?)(?<![\w@])@[\w][^\[\]\n]*)\](?!\()")
PANDOC_KEY_RE = re.compile(r"(?<![\w@])@([\w][\w:.#$/%&+?<>~\-]*)")

# Author-Year citation patterns (English & Chinese)
_YEAR_PART = r"(?:18|19|20|21)\d{2}[a-z]?"
_EN_AUTHOR_CHUNK = (
    r"[A-Z][A-Za-z'\-]+"
    r"(?:\s+(?:van|von|de|del|der|la|le|da|di)\s+[A-Z][A-Za-z'\-]+)?"
    r"(?:\s+(?:&|and)\s+[A-Z][A-Za-z'\-]+|\s+et\s+al\.?)?"
)
_ZH_AUTHOR_CHUNK = r"[\u4e00-\u9fff]{2,4}(?:(?:和|与|、)[\u4e00-\u9fff]{2,4}|等)?"

PAREN_AY_RE = re.compile(
    r"[(\（]([^()\（\）\n]{4,180})[)\）]"
)
AY_ITEM_EN_RE = re.compile(
    r"(?:see\s+|e\.g\.,?\s+|cf\.\s+)?(" + _EN_AUTHOR_CHUNK + r"),?\s+(" + _YEAR_PART + r"(?:\s*,\s*" + _YEAR_PART + r")*)"
)
AY_ITEM_ZH_RE = re.compile(
    r"(" + _ZH_AUTHOR_CHUNK + r")[,，\s]*(" + _YEAR_PART + r"(?:\s*[,，]\s*" + _YEAR_PART + r")*)"
)
NARRATIVE_AY_EN_RE = re.compile(
    r"\b(" + _EN_AUTHOR_CHUNK + r")\s*\((" + _YEAR_PART + r"(?:\s*,\s*" + _YEAR_PART + r")*)\)"
)
NARRATIVE_AY_ZH_RE = re.compile(
    r"(" + _ZH_AUTHOR_CHUNK + r")\s*[(\（](" + _YEAR_PART + r"(?:\s*[,，]\s*" + _YEAR_PART + r")*)[)\）]"
)


def _norm_digits(value: str) -> str:
    return value.translate(_FW_DIGITS)


def expand_numeric_group(group: str) -> List[str]:
    normalized = _norm_digits(group)
    normalized = re.sub(r"[，；、]", ",", normalized)
    values: List[str] = []
    for part in re.split(r"[,;]", normalized):
        part = part.strip()
        if not part:
            continue
        range_match = re.fullmatch(r"(\d+)\s*[-–—~]\s*(\d+)", part)
        if range_match:
            start, end = int(range_match.group(1)), int(range_match.group(2))
            if start < 1 or end < start or end - start > 500:
                raise CitationToolError(f"Invalid or excessive citation range: {part}")
            values.extend(str(v) for v in range(start, end + 1))
        elif part.isdigit():
            num = int(part)
            if num < 1:
                raise CitationToolError(f"Non-positive citation number: {part}")
            values.append(str(num))
        else:
            raise CitationToolError(f"Cannot parse numeric citation: {group}")
    return list(dict.fromkeys(values))


# ---------- DOCX extraction (document + tables + footnotes + endnotes + Word fields) ----------

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _extract_docx_xml_paragraphs(xml_bytes: bytes, source_label: str) -> Tuple[List[str], List[str], List[Dict[str, str]], List[Dict[str, object]]]:
    root = ET.fromstring(xml_bytes)
    paragraphs: List[str] = []
    locators: List[str] = []
    fields_detected: List[Dict[str, str]] = []
    bare_sups: List[Dict[str, object]] = []
    _unit_prev_re = re.compile(r"(?:\d|cm|mm|nm|km|kg|mg|m|s|K|mol|Hz|Pa|eV|Ca|Mg|Na|Fe|Cu|Zn|Al|Cl|O|H|N|S|\^)$")
    for idx, p in enumerate(root.iter(_W_NS + "p"), 1):
        pieces: List[str] = []
        instr_pieces: List[str] = []
        loc = f"{source_label} paragraph {idx}"
        for elem in p.iter():
            if elem.tag == _W_NS + "r":
                rpr = elem.find(_W_NS + "rPr")
                is_sup = False
                if rpr is not None:
                    va = rpr.find(_W_NS + "vertAlign")
                    if va is not None and va.attrib.get(_W_NS + "val") == "superscript":
                        is_sup = True
                run_txt = "".join(t.text or "" for t in elem.findall(_W_NS + "t"))
                if is_sup and run_txt.strip():
                    st = run_txt.strip()
                    prev = "".join(pieces).rstrip()
                    if (
                        re.fullmatch(r"[1-9][0-9]*(?:\s*[,，;；、\-–—]\s*[1-9][0-9]*)*", st)
                        and not _unit_prev_re.search(prev)
                        and not (st.isdigit() and int(st) >= 1900)
                    ):
                        bare_sups.append({"locator": loc, "raw": st, "preceding": prev[-40:]})
            elif elem.tag == _W_NS + "t" and elem.text:
                pieces.append(elem.text)
            elif elem.tag == _W_NS + "instrText" and elem.text:
                instr_pieces.append(elem.text)
        text = "".join(pieces)
        paragraphs.append(text)
        locators.append(loc)
        instr = "".join(instr_pieces).strip()
        if instr and re.search(r"\b(?:CITATION|ADDIN\s+ZOTERO\w*|ADDIN\s+EN\.CITE\w*|ADDIN\s+CSL\w*|REF|NOTEREF)\b", instr, flags=re.I):
            fields_detected.append({"locator": loc, "instruction": instr[:200]})
    return paragraphs, locators, fields_detected, bare_sups


def read_docx_manuscript(path: Path) -> Tuple[List[str], List[str], Dict[str, object]]:
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise CitationToolError(f"{path}: missing word/document.xml")
            all_lines: List[str] = []
            all_locators: List[str] = []
            all_fields: List[Dict[str, str]] = []
            all_bare_sups: List[Dict[str, object]] = []
            for part_name, short in (
                ("word/document.xml", f"{path}:document.xml"),
                ("word/footnotes.xml", f"{path}:footnotes.xml"),
                ("word/endnotes.xml", f"{path}:endnotes.xml"),
            ):
                if part_name in names:
                    try:
                        p_lines, p_locs, p_fields, p_sups = _extract_docx_xml_paragraphs(zf.read(part_name), short)
                    except ET.ParseError as exc:
                        raise CitationToolError(f"{path}: malformed {part_name}: {exc}") from exc
                    all_lines.extend(p_lines)
                    all_locators.extend(p_locs)
                    all_fields.extend(p_fields)
                    all_bare_sups.extend(p_sups)
    except (OSError, zipfile.BadZipFile) as exc:
        raise CitationToolError(f"{path}: cannot open DOCX: {exc}") from exc
    meta = {
        "has_word_citation_fields": bool(all_fields),
        "word_fields_detected": all_fields,
        "bare_superscript_candidates": all_bare_sups,
        "parts_scanned": [p for p in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml") if p in names],
    }
    return all_lines, all_locators, meta


def load_manuscript(path: Path) -> Tuple[List[str], List[str], str, Dict[str, object]]:
    if not path.is_file():
        raise CitationToolError(f"Manuscript is not a readable file: {path}")
    suffix = path.suffix.lower()
    if suffix == ".docx":
        lines, locators, meta = read_docx_manuscript(path)
        return lines, locators, "docx", meta
    if suffix not in {".md", ".markdown", ".txt", ".tex", ".ltx", ".html", ".htm"}:
        raise CitationToolError(
            f"Unsupported manuscript format: {suffix}; supported: .md, .txt, .tex, .ltx, .html, .docx"
        )
    text = read_text(path)
    lines = text.splitlines()
    locators = [f"{path}:line {idx}" for idx in range(1, len(lines) + 1)]
    mode = "tex" if suffix in {".tex", ".ltx"} else ("html" if suffix in {".html", ".htm"} else "plain-text")
    return lines, locators, mode, {}


# ---------- Protected-region masking (code, comments, links, TeX optional args, math) ----------

def _blank_match(match: re.Match[str]) -> str:
    return " " * len(match.group(0))


def _mask_inline_backticks(line: str) -> str:
    chars = list(line)
    i = 0
    n = len(chars)
    while i < n:
        if chars[i] == "`":
            j = i
            while j < n and chars[j] == "`":
                j += 1
            tick_len = j - i
            close = line.find("`" * tick_len, j)
            if close != -1:
                for k in range(i, close + tick_len):
                    chars[k] = " "
                i = close + tick_len
                continue
            i = j
        else:
            i += 1
    return "".join(chars)


def mask_lines_for_scanning(lines: Sequence[str], is_tex: bool = False) -> List[str]:
    """Return same-length masked lines where comments, code, link defs, and non-citation math/TeX args are spaces."""
    masked: List[str] = []
    fenced = False
    fence_char = ""
    fence_len = 0
    in_html_comment = False
    in_tex_verbatim: Optional[str] = None
    in_yaml_frontmatter = len(lines) > 1 and lines[0].strip() == "---"
    in_display_math = False

    for idx, raw_line in enumerate(lines):
        if in_yaml_frontmatter:
            masked.append(" " * len(raw_line))
            if idx > 0 and raw_line.strip() in {"---", "..."}:
                in_yaml_frontmatter = False
            continue

        # Markdown fenced code blocks
        fence_m = re.match(r"^\s*(`{3,}|~{3,})", raw_line)
        if fence_m and not is_tex:
            tok = fence_m.group(1)
            if not fenced:
                fenced, fence_char, fence_len = True, tok[0], len(tok)
                masked.append(" " * len(raw_line))
                continue
            if tok[0] == fence_char and len(tok) >= fence_len and raw_line.strip() == tok:
                fenced = False
                masked.append(" " * len(raw_line))
                continue
        if fenced:
            masked.append(" " * len(raw_line))
            continue

        # TeX verbatim / listing / minted / comment environments
        if in_tex_verbatim:
            masked.append(" " * len(raw_line))
            if re.search(rf"\\end\{{{in_tex_verbatim}\}}", raw_line):
                in_tex_verbatim = None
            continue
        verb_begin = re.search(r"\\begin\{(verbatim|lstlisting|minted|comment)\*?\}", raw_line)
        if verb_begin:
            in_tex_verbatim = verb_begin.group(1)
            masked.append(" " * len(raw_line))
            continue

        line = raw_line

        # Multiline HTML comments
        if in_html_comment:
            end_pos = line.find("-->")
            if end_pos == -1:
                masked.append(" " * len(line))
                continue
            line = " " * (end_pos + 3) + line[end_pos + 3 :]
            in_html_comment = False
        line = re.sub(r"<!--.*?-->", _blank_match, line)
        open_comment = line.find("<!--")
        if open_comment != -1:
            line = line[:open_comment] + " " * (len(line) - open_comment)
            in_html_comment = True

        # Markdown reference link definitions and footnote definitions at line start
        if not is_tex and re.match(r"^\s*\[[^\]]+\]:\s*\S+", line):
            masked.append(" " * len(line))
            continue

        # Display math blocks $$...$$
        if line.strip().startswith("$$") and line.strip() == "$$":
            in_display_math = not in_display_math
            masked.append(" " * len(line))
            continue
        if in_display_math:
            masked.append(" " * len(line))
            continue

        # Inline backtick code spans
        if not is_tex and "`" in line:
            line = _mask_inline_backticks(line)

        # Markdown footnotes [^1]
        if not is_tex:
            line = re.sub(r"\[\^[^\]]+\]", _blank_match, line)

        # TeX comments (% not preceded by \) and \verb|...|
        if is_tex or "\\" in line:
            line = re.sub(r"\\verb\*?(.)(.*?)\1", _blank_match, line)
            if is_tex:
                m_pct = re.search(r"(?<!\\)%", line)
                if m_pct:
                    line = line[: m_pct.start()] + " " * (len(line) - m_pct.start())

        # Mask inline math $...$ EXCEPT explicit superscript citations $^{[1,3]}$
        def _mask_math(m: re.Match[str]) -> str:
            txt = m.group(0)
            if re.fullmatch(r"\$\^\{\[" + _NUM_BODY + r"\]\}\$", txt):
                return txt
            return " " * len(txt)

        line = re.sub(r"\$\$[^$]+\$\$|\$(?!\s)[^$\n]+?(?<!\s)\$", _mask_math, line)
        masked.append(line)

    return masked


def mask_tex_non_numeric_brackets(line: str) -> str:
    """Mask optional [...] arguments of LaTeX/BibLaTeX commands so page numbers aren't parsed as numeric citations."""
    chars = list(line)

    def _blank_brackets(span_start: int, span_end: int) -> None:
        segment = line[span_start:span_end]
        for m in re.finditer(r"\[[^\]]*\]", segment):
            for k in range(span_start + m.start(), span_start + m.end()):
                chars[k] = " "

    for pat in (
        MULTI_TEX_CITE_RE,
        SINGLE_TEX_CITE_RE,
        re.compile(r"\\(?:item|sqrt|begin\{[^}]+\}|documentclass|usepackage|caption|section|subsection|chapter|includegraphics|multicolumn|rule|vspace|hspace|\\)\*?(?:\[[^\]]*\])+"),
    ):
        for m in pat.finditer(line):
            _blank_brackets(m.start(), m.end())
    return "".join(chars)


# ---------- Reference Section Detection ----------

def heading_info(line: str) -> Optional[Tuple[int, str]]:
    m = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
    if m:
        return len(m.group(1)), m.group(2).strip()
    html_m = re.match(r"^\s*<h([1-6])[^>]*>(.+?)</h\1>\s*$", line, flags=re.I)
    if html_m:
        return int(html_m.group(1)), re.sub(r"<[^>]+>", "", html_m.group(2)).strip()
    tex_m = re.match(r"^\s*\\(section|chapter|subsection)\*?\{([^}]+)\}", line)
    if tex_m:
        lvl = 1 if tex_m.group(1) in {"chapter", "section"} else 2
        return lvl, tex_m.group(2).strip()
    if re.match(r"^\s*\\begin\{thebibliography\}", line):
        return 1, "References"
    stripped = re.sub(r"<[^>]+>", "", line).strip().strip("*_").strip().rstrip("：:")
    if is_reference_heading(stripped):
        return 1, stripped
    return None


def is_reference_heading(title: str) -> bool:
    cleaned = re.sub(r"[*_`<>\[\]]", "", title).strip().rstrip("：:")
    # Strip optional leading section numbering like "5.", "5 ", "6.1 ", "五、", "（五）"
    cleaned = re.sub(r"^(?:(?:\d+(?:\.\d+)*|[IVX]+|[一二三四五六七八九十]+)[.．、\s]+|[(（][一二三四五六七八九十\d]+[)）]\s*)", "", cleaned).strip()
    low = cleaned.casefold()
    return low in REFERENCE_HEADING_KEYWORDS


def find_reference_sections(lines: Sequence[str], masked_lines: Sequence[str]) -> List[Dict[str, object]]:
    sections: List[Dict[str, object]] = []
    n = len(lines)
    idx = 0
    while idx < n:
        if not masked_lines[idx].strip() and lines[idx].strip():
            idx += 1
            continue
        info = heading_info(lines[idx])
        if info and is_reference_heading(info[1]):
            start = idx
            level = info[0]
            is_bib_env = bool(re.match(r"^\s*\\begin\{thebibliography\}", lines[idx]))
            end = n
            for j in range(start + 1, n):
                if is_bib_env and re.match(r"^\s*\\end\{thebibliography\}", lines[j]):
                    end = j + 1
                    break
                if not is_bib_env:
                    next_info = heading_info(lines[j])
                    if next_info and next_info[0] <= level and not REFERENCE_ENTRY_RE.match(lines[j]):
                        end = j
                        break
            entries = _parse_section_entries(lines, start + 1, end - (1 if is_bib_env else 0))
            sections.append({
                "start": start,
                "end": end,
                "level": level,
                "heading": lines[start].strip(),
                "is_thebibliography": is_bib_env,
                "entries": entries,
            })
            idx = end
        else:
            idx += 1
    return sections


def _parse_section_entries(lines: Sequence[str], start: int, end: int) -> List[Dict[str, object]]:
    starts: List[Tuple[int, str, str]] = []  # (line_index, label_or_key, kind)
    for i in range(start, end):
        bib_m = BIBITEM_RE.match(lines[i])
        if bib_m:
            starts.append((i, bib_m.group(2).strip(), "bibitem"))
            continue
        ref_m = REFERENCE_ENTRY_RE.match(lines[i])
        if ref_m:
            raw_lbl = next(g for g in (ref_m.group(3), ref_m.group(4), ref_m.group(5), ref_m.group(6), ref_m.group(7), ref_m.group(8)) if g is not None)
            lbl = str(int(_norm_digits(raw_lbl)))
            starts.append((i, lbl, "numeric"))

    entries: List[Dict[str, object]] = []
    if starts:
        for pos, (line_idx, label, kind) in enumerate(starts):
            block_end = starts[pos + 1][0] if pos + 1 < len(starts) else end
            # Trim trailing blank lines from entry block
            actual_end = block_end
            while actual_end > line_idx + 1 and not lines[actual_end - 1].strip():
                actual_end -= 1
            raw_text = "\n".join(lines[line_idx:actual_end])
            parsed = parse_reference_entry_text(raw_text, label=label, line=line_idx + 1)
            parsed["record_id"] = f"msref_{len(entries) + 1:04d}"
            entries.append({
                "label": label,
                "kind": kind,
                "line_index": line_idx,
                "block_start": line_idx,
                "block_end": block_end,
                "text": raw_text,
                "parsed_record": parsed,
                "parsed": {
                    "title": parsed["title"],
                    "title_normalized": parsed["title_normalized"],
                    "doi": parsed["doi"],
                    "arxiv_id": parsed["arxiv_id"],
                    "year": parsed["year"],
                    "first_author": parsed["first_author"],
                    "first_author_full": parsed["first_author_full"],
                    "container": parsed["container"],
                    "volume": parsed["volume"],
                    "number": parsed["number"],
                    "pages": parsed["pages"],
                    "language": parsed["language"],
                },
            })
    else:
        # Unnumbered author-year reference list (non-empty paragraphs)
        for i in range(start, end):
            stripped = lines[i].strip()
            if len(stripped) >= 20 and not stripped.startswith("<!--"):
                parsed = parse_reference_entry_text(stripped, label=f"ay_{len(entries)+1}", line=i + 1)
                parsed["record_id"] = f"msref_{len(entries) + 1:04d}"
                entries.append({
                    "label": f"ay_{len(entries) + 1}",
                    "kind": "unnumbered",
                    "line_index": i,
                    "block_start": i,
                    "block_end": i + 1,
                    "text": stripped,
                    "parsed_record": parsed,
                    "parsed": {
                        "title": parsed["title"],
                        "title_normalized": parsed["title_normalized"],
                        "doi": parsed["doi"],
                        "arxiv_id": parsed["arxiv_id"],
                        "year": parsed["year"],
                        "first_author": parsed["first_author"],
                        "first_author_full": parsed["first_author_full"],
                        "container": parsed["container"],
                        "volume": parsed["volume"],
                        "number": parsed["number"],
                        "pages": parsed["pages"],
                        "language": parsed["language"],
                    },
                })
    return entries


# ---------- Sentence & preceding-clause extraction ----------

def extract_sentence_context(line: str, start: int, end: int) -> Tuple[str, str]:
    """Return (hosting_sentence, preceding_clause) around [start:end] on a line."""
    sent_breaks = ".!?。！？"
    left = start
    while left > 0:
        ch = line[left - 1]
        if ch in sent_breaks:
            # Avoid splitting on decimal points like 3.5 or initials like J. Smith or et al.
            if ch == "." and left >= 2 and line[left - 2].isdigit() and left < len(line) and line[left].isdigit():
                left -= 1
                continue
            if ch == "." and line[max(0, left - 4) : left].casefold() in {"al.", "fig.", "eq.", "no.", "dr."}:
                left -= 1
                continue
            break
        left -= 1
    right = end
    while right < len(line):
        ch = line[right]
        right += 1
        if ch in sent_breaks:
            if ch == "." and right < len(line) and line[right].isdigit():
                continue
            break
    sentence = line[left:right].strip()
    # Preceding clause: up to start, back to last clause delimiter (;, :, ，, ；, ： or sentence start)
    clause_left = start
    while clause_left > left:
        if line[clause_left - 1] in ";；":
            break
        clause_left -= 1
    preceding = line[clause_left:start].strip()
    return sentence, preceding


# ---------- Citation Scanning ----------

def scan_citations(
    lines: Sequence[str],
    masked_lines: Sequence[str],
    locators: Sequence[str],
    excluded_ranges: Sequence[Tuple[int, int]],
    is_tex: bool = False,
) -> Tuple[List[Dict[str, object]], List[Dict[str, object]], List[Dict[str, object]]]:
    numeric_hits: List[Dict[str, object]] = []
    keyed_hits: List[Dict[str, object]] = []
    ay_hits: List[Dict[str, object]] = []

    def _is_excluded(line_idx: int) -> bool:
        return any(s <= line_idx < e for s, e in excluded_ranges)

    for idx, line in enumerate(lines):
        if _is_excluded(idx):
            continue
        searchable = masked_lines[idx]
        if not searchable.strip():
            continue
        loc = locators[idx] if idx < len(locators) else f"line {idx + 1}"

        # 1. Keyed citations (LaTeX/BibLaTeX + Pandoc + [[cite:key]])
        k_matches: List[Tuple[int, int, str, List[str], str]] = []
        occupied: List[Tuple[int, int]] = []
        for m in MULTI_TEX_CITE_RE.finditer(searchable):
            keys: List[str] = []
            for grp in re.findall(r"\{([^}]+)\}", m.group(2)):
                keys.extend(k.strip() for k in grp.split(",") if k.strip())
            k_matches.append((m.start(), m.end(), m.group(0), keys, f"tex:{m.group(1)}"))
            occupied.append((m.start(), m.end()))
        for m in SINGLE_TEX_CITE_RE.finditer(searchable):
            if any(s <= m.start() < e for s, e in occupied):
                continue
            keys = [k.strip() for k in m.group(3).split(",") if k.strip()]
            k_matches.append((m.start(), m.end(), m.group(0), keys, f"tex:{m.group(1)}"))
            occupied.append((m.start(), m.end()))
        for m in WIKI_CITE_RE.finditer(searchable):
            k_matches.append((m.start(), m.end(), m.group(0), [m.group(1).strip()], "wiki"))
            occupied.append((m.start(), m.end()))
        for m in PANDOC_GROUP_RE.finditer(searchable):
            if any(s <= m.start() < e for s, e in occupied):
                continue
            keys = PANDOC_KEY_RE.findall(m.group(1))
            if keys:
                k_matches.append((m.start(), m.end(), m.group(0), keys, "pandoc"))
                occupied.append((m.start(), m.end()))
        for s, e, raw, keys, style in sorted(k_matches, key=lambda x: x[0]):
            sent, clause = extract_sentence_context(line, s, e)
            keyed_hits.append({
                "locator": loc,
                "line_index": idx,
                "char_start": s,
                "char_end": e,
                "raw": raw,
                "style": style,
                "keys": keys,
                "is_nocite_all": style == "tex:nocite" and keys == ["*"],
                "sentence_text": sent,
                "preceding_clause": clause,
            })

        # 2. Numeric citations (masking LaTeX optional brackets first!)
        num_searchable = mask_tex_non_numeric_brackets(searchable) if (is_tex or "\\" in searchable) else searchable
        for m in NUMERIC_CITATION_RE.finditer(num_searchable):
            if any(s <= m.start() < e for s, e in occupied):
                continue
            grp = next((g for g in m.groups() if g is not None), "")
            if not grp:
                continue
            try:
                labels = expand_numeric_group(grp)
            except CitationToolError:
                continue
            # Filter false positive standalone years like [2020] when 4-digit year > 1899
            if len(labels) == 1 and int(labels[0]) >= 1900:
                continue
            sent, clause = extract_sentence_context(line, m.start(), m.end())
            numeric_hits.append({
                "locator": loc,
                "line_index": idx,
                "char_start": m.start(),
                "char_end": m.end(),
                "raw": line[m.start() : m.end()],
                "labels": labels,
                "sentence_text": sent,
                "preceding_clause": clause,
            })

        # 3. Author-Year citations (parenthetical + narrative, EN + ZH)
        ay_occupied: List[Tuple[int, int]] = []
        for m in PAREN_AY_RE.finditer(searchable):
            inner = m.group(1)
            # Split by semicolon for multi-citation parentheses
            parsed_items: List[Dict[str, str]] = []
            for seg in re.split(r"[;；]", inner):
                seg = seg.strip()
                if not seg:
                    continue
                hit_en = AY_ITEM_EN_RE.search(seg)
                hit_zh = AY_ITEM_ZH_RE.search(seg) if not hit_en and contains_cjk(seg) else None
                hit = hit_en or hit_zh
                if hit:
                    author_str = hit.group(1).strip()
                    years_str = hit.group(2)
                    for yr_tok in re.findall(r"(?:18|19|20|21)\d{2}[a-z]?", years_str):
                        parsed_items.append({
                            "author_raw": author_str,
                            "year": yr_tok[:4],
                            "year_suffix": yr_tok[4:] if len(yr_tok) > 4 else "",
                        })
            if parsed_items:
                sent, clause = extract_sentence_context(line, m.start(), m.end())
                ay_hits.append({
                    "locator": loc,
                    "line_index": idx,
                    "char_start": m.start(),
                    "char_end": m.end(),
                    "raw": line[m.start() : m.end()],
                    "form": "parenthetical",
                    "items": parsed_items,
                    "sentence_text": sent,
                    "preceding_clause": clause,
                })
                ay_occupied.append((m.start(), m.end()))

        for pat in (NARRATIVE_AY_EN_RE, NARRATIVE_AY_ZH_RE):
            for m in pat.finditer(searchable):
                if any(s <= m.start() < e for s, e in ay_occupied):
                    continue
                author_str = m.group(1).strip()
                years_str = m.group(2)
                parsed_items = [
                    {
                        "author_raw": author_str,
                        "year": yr_tok[:4],
                        "year_suffix": yr_tok[4:] if len(yr_tok) > 4 else "",
                    }
                    for yr_tok in re.findall(r"(?:18|19|20|21)\d{2}[a-z]?", years_str)
                ]
                if parsed_items:
                    sent, clause = extract_sentence_context(line, m.start(), m.end())
                    ay_hits.append({
                        "locator": loc,
                        "line_index": idx,
                        "char_start": m.start(),
                        "char_end": m.end(),
                        "raw": line[m.start() : m.end()],
                        "form": "narrative",
                        "items": parsed_items,
                        "sentence_text": sent,
                        "preceding_clause": clause,
                    })
                    ay_occupied.append((m.start(), m.end()))

    return numeric_hits, keyed_hits, ay_hits


# ---------- Reference-to-Library & Author-Year Binding ----------

def match_reference_entry_to_library(
    entry: Dict[str, object],
    records: Sequence[Dict[str, object]],
) -> Dict[str, object]:
    """Bind a manuscript reference-list entry to candidate library record(s) with explainable score."""
    parsed = entry.get("parsed") or {}
    assert isinstance(parsed, dict)
    e_doi = str(parsed.get("doi") or "")
    e_arxiv = str(parsed.get("arxiv_id") or "")
    e_tnorm = str(parsed.get("title_normalized") or "")
    e_tokens = title_tokens(str(parsed.get("title") or entry.get("text") or ""))
    e_year = str(parsed.get("year") or "")
    e_author = parse_author_name(str(parsed.get("first_author_full") or "")) if parsed.get("first_author_full") else {}
    raw_norm = alnum_norm(str(entry.get("text") or ""))

    candidates: List[Dict[str, object]] = []
    for rec in records:
        r_doi = str(rec.get("doi") or "")
        r_arxiv = str(rec.get("arxiv_id") or "")
        r_tnorm = str(rec.get("title_normalized") or "")
        r_tokens = title_tokens(str(rec.get("title") or ""))
        r_year = str(rec.get("year") or "")
        r_authors = rec.get("authors") or []
        r_first = r_authors[0] if r_authors else {}

        score = 0.0
        reasons: List[str] = []
        if e_doi and r_doi and e_doi == r_doi:
            score += 1.0
            reasons.append("exact_doi")
        if e_arxiv and r_arxiv and e_arxiv == r_arxiv:
            score += 0.95
            reasons.append("exact_arxiv")
        if r_tnorm and len(r_tnorm) >= 12 and r_tnorm in raw_norm:
            score += 0.85
            reasons.append("title_contained_in_entry")
        elif e_tnorm and r_tnorm:
            sim = difflib.SequenceMatcher(None, e_tnorm, r_tnorm, autojunk=False).ratio()
            if sim >= 0.85:
                score += sim * 0.85
                reasons.append(f"title_sim:{sim:.2f}")
            elif e_tokens and r_tokens:
                jacc = len(e_tokens & r_tokens) / max(1, len(e_tokens | r_tokens))
                if jacc >= 0.55:
                    score += jacc * 0.70
                    reasons.append(f"title_jaccard:{jacc:.2f}")
        if e_year and r_year and e_year == r_year:
            score += 0.12
            reasons.append("same_year")
        if e_author and r_first:
            ok, why = authors_compatible(e_author, r_first)
            if ok:
                score += 0.15
                reasons.append(why)

        if score >= 0.60:
            candidates.append({
                "source_id": rec["source_id"],
                "record_id": rec["record_id"],
                "key": rec["key"],
                "title": rec["title"],
                "year": rec["year"],
                "score": round(score, 4),
                "reasons": reasons,
            })

    candidates.sort(key=lambda c: (-float(c["score"]), str(c["source_id"])))
    if not candidates:
        status = "unmatched"
    elif len(candidates) == 1:
        status = "unique"
    elif float(candidates[0]["score"]) - float(candidates[1]["score"]) >= 0.25:
        status = "unique"
        candidates = candidates[:1]
    else:
        status = "ambiguous"

    return {
        "label": entry["label"],
        "identity_status": status,
        "candidate_source_ids": [c["source_id"] for c in candidates],
        "candidates": candidates[:5],
    }


def match_author_year_citations(
    ay_hits: Sequence[Dict[str, object]],
    records: Sequence[Dict[str, object]],
) -> Dict[str, object]:
    matches: List[Dict[str, object]] = []
    unmatched: List[Dict[str, object]] = []
    ambiguity_groups: Dict[Tuple[str, str], List[str]] = {}

    # Detect same first-author surname + same year in library needing a/b disambiguation
    by_ay: Dict[Tuple[str, str], List[Dict[str, object]]] = {}
    for rec in records:
        fa = str(rec.get("first_author") or "")
        yr = str(rec.get("year") or "")
        if fa and yr:
            by_ay.setdefault((fa, yr), []).append(rec)
    for (fa, yr), group in by_ay.items():
        # Distinct normalized titles with same author & year
        distinct_titles = {str(r.get("title_normalized") or r["source_id"]) for r in group}
        if len(distinct_titles) > 1:
            ambiguity_groups[(fa, yr)] = [str(r["source_id"]) for r in group]

    for hit in ay_hits:
        for item in hit.get("items", []):
            raw_a = re.sub(r"\s*(?:et\s+al\.?|等)$", "", str(item["author_raw"]), flags=re.I).strip()
            # Take first author before '&', 'and', '和', '与', '、'
            first_part = re.split(r"\s+(?:&|and)\s+|[和与、]", raw_a)[0].strip()
            parsed_a = parse_author_name(first_part)
            yr = str(item["year"])
            cands: List[Dict[str, object]] = []
            for rec in records:
                if str(rec.get("year") or "") != yr:
                    continue
                r_authors = rec.get("authors") or []
                if not r_authors:
                    continue
                ok, why = authors_compatible(parsed_a, r_authors[0])
                if ok:
                    cands.append({
                        "source_id": rec["source_id"],
                        "key": rec["key"],
                        "title": rec["title"],
                        "match_reason": why,
                    })
            entry = {
                "locator": hit["locator"],
                "raw": hit["raw"],
                "author_raw": item["author_raw"],
                "year": yr,
                "year_suffix": item["year_suffix"],
                "candidates": cands,
                "status": "unique" if len(cands) == 1 else ("ambiguous" if len(cands) > 1 else "unmatched"),
            }
            matches.append(entry)
            if not cands:
                unmatched.append(entry)

    return {
        "matches": matches,
        "unmatched": unmatched,
        "disambiguation_needed": [
            {"first_author": fa, "year": yr, "source_ids": sids}
            for (fa, yr), sids in sorted(ambiguity_groups.items())
        ],
    }


# ---------- Placement Diagnostics ("挂得对") ----------

_ATTR_CUE_RE = re.compile(
    r"(?:研究表明|已有研究|既往研究|先前研究|前期研究|文献报道|据报道|学者提出|研究发现|已有文献|与.*一致|相比.*提高|"
    r"\b(?:previous\s+stud(?:y|ies)|prior\s+work|earlier\s+work|consistent\s+with|in\s+line\s+with|"
    r"reported\s+that|has\s+been\s+shown|have\s+shown|proposed\s+by|introduced\s+by|according\s+to|as\s+described\s+in)\b)",
    flags=re.I,
)
_QUANT_CUE_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*%|p\s*[<≤=]\s*0\.\d+|±\s*\d|fold\s+(?:increase|decrease|higher|lower)|"
    r"提高[了]?\s*\d+(?:\.\d+)?%|降低[了]?\s*\d+(?:\.\d+)?%|达到\s*\d+(?:\.\d+)?%)",
    flags=re.I,
)
_SELF_RESULT_RE = re.compile(
    r"(?:本研究|本文|我们的|实验结果表明|如[图表]\s*\d|见[图表]\s*\d|"
    r"\b(?:in\s+this\s+(?:study|paper|work)|our\s+(?:results?|experiments?|findings?|method|model)|"
    r"as\s+shown\s+in\s+(?:fig(?:ure)?|table)\.?|table\s+\d+|fig(?:ure)?\.?\s+\d+)\b)",
    flags=re.I,
)
_CAPTION_RE = re.compile(r"^\s*(?:\*{0,2})(?:Fig(?:ure)?\.?\s*\d+|Table\s*\d+|图\s*\d+|表\s*\d+)[:：.\s]", flags=re.I)


def diagnose_placement(
    lines: Sequence[str],
    masked_lines: Sequence[str],
    locators: Sequence[str],
    excluded_ranges: Sequence[Tuple[int, int]],
    numeric_hits: Sequence[Dict[str, object]],
    keyed_hits: Sequence[Dict[str, object]],
    ay_hits: Sequence[Dict[str, object]],
) -> List[Dict[str, object]]:
    """Detect common academic citation placement flaws ('挂得对')."""
    warnings: List[Dict[str, object]] = []
    hits_by_line: Dict[int, List[Dict[str, object]]] = {}
    for h in (*numeric_hits, *keyed_hits, *ay_hits):
        hits_by_line.setdefault(int(h["line_index"]), []).append(h)

    def _is_excluded(idx: int) -> bool:
        return any(s <= idx < e for s, e in excluded_ranges)

    for idx, line in enumerate(lines):
        if _is_excluded(idx):
            continue
        searchable = masked_lines[idx]
        stripped = line.strip()
        if not stripped or heading_info(line) is not None:
            continue
        loc = locators[idx] if idx < len(locators) else f"line {idx + 1}"
        line_hits = hits_by_line.get(idx, [])

        # 1. Caption-attached citation warning
        if _CAPTION_RE.match(stripped) and line_hits:
            warnings.append({
                "code": "caption_attached_citation",
                "locator": loc,
                "severity": "info",
                "message": "Citation appears inside a figure/table caption; confirm whether the corresponding analytical claim in body text is also cited.",
                "citations": [h["raw"] for h in line_hits],
            })

        # 2. Paragraph-end citation dump (>=3 distinct refs clustered only at end of a multi-sentence paragraph)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s*", stripped) if len(s.strip()) >= 12]
        if len(sentences) >= 2 and line_hits:
            total_refs = sum(
                len(h.get("labels", [])) or len(h.get("keys", [])) or len(h.get("items", []))
                for h in line_hits
            )
            last_hit = max(line_hits, key=lambda h: int(h["char_end"]))
            first_hit = min(line_hits, key=lambda h: int(h["char_start"]))
            if total_refs >= 3 and int(first_hit["char_start"]) >= int(len(line) * 0.72):
                warnings.append({
                    "code": "paragraph_end_citation_dump",
                    "locator": loc,
                    "severity": "warning",
                    "message": f"{total_refs} references are clustered near the end of a {len(sentences)}-sentence paragraph with no earlier in-paragraph citations; check clause-level attachment.",
                    "raw": last_hit["raw"],
                    "snippet": stripped[:160],
                })

        # 3. Citation placed AFTER terminal period in numeric style (e.g., "...effective. [1]")
        for h in numeric_hits:
            if int(h["line_index"]) != idx:
                continue
            cs = int(h["char_start"])
            before = line[:cs].rstrip()
            if before.endswith((".", "。")) and not before.endswith(("et al.", "Fig.", "Eq.", "vs.", "e.g.", "i.e.")):
                warnings.append({
                    "code": "citation_after_terminal_punctuation",
                    "locator": loc,
                    "severity": "info",
                    "message": f"Numeric citation {h['raw']} appears after sentence-ending punctuation; verify against target journal/GB-T 7714 rule.",
                    "raw": h["raw"],
                })

        # 4. Uncited attribution / quantitative claim sentences
        if not _CAPTION_RE.match(stripped):
            for sent in sentences:
                # Skip if sentence already contains a citation marker
                if NUMERIC_CITATION_RE.search(sent) or SINGLE_TEX_CITE_RE.search(sent) or PANDOC_GROUP_RE.search(sent):
                    continue
                if any(h["raw"] in sent for h in ay_hits if int(h["line_index"]) == idx):
                    continue
                if _SELF_RESULT_RE.search(sent):
                    continue
                has_attr = bool(_ATTR_CUE_RE.search(sent))
                has_quant = bool(_QUANT_CUE_RE.search(sent))
                if has_attr or has_quant:
                    warnings.append({
                        "code": "uncited_claim_candidate",
                        "locator": loc,
                        "severity": "warning" if has_attr else "info",
                        "cue": "attribution" if has_attr else "quantitative",
                        "message": "Sentence contains prior-work attribution or quantitative claim without an in-sentence citation; verify if external source support is needed.",
                        "sentence": sent[:220],
                    })

    return warnings


# ---------- Full Manuscript Audit ----------

def audit_manuscript(path: Path, records: Sequence[Dict[str, object]]) -> Dict[str, object]:
    lines, locators, mode, extra_meta = load_manuscript(path)
    is_tex = mode == "tex"
    masked = mask_lines_for_scanning(lines, is_tex=is_tex)
    sections = find_reference_sections(lines, masked)
    excluded = [(int(sec["start"]), int(sec["end"])) for sec in sections]

    numeric, keyed, ay_hits = scan_citations(lines, masked, locators, excluded, is_tex=is_tex)
    primary_entries = list(sections[0]["entries"]) if sections else []
    all_entries = [e for sec in sections for e in sec["entries"]]

    # Match manuscript reference entries to loaded libraries
    ref_matches = [match_reference_entry_to_library(e, records) for e in all_entries] if records else []
    ref_match_by_label = {str(m["label"]): m for m in ref_matches}

    # Build normalized per-citation slots (handling same-line repeated labels cleanly!)
    citation_slots: List[Dict[str, object]] = []
    occ_counter: Dict[Tuple[str, str, str], int] = {}

    for h in numeric:
        for lbl in h["labels"]:
            key_t = (str(h["locator"]), "numeric", str(lbl))
            occ_counter[key_t] = occ_counter.get(key_t, 0) + 1
            rm = ref_match_by_label.get(str(lbl), {})
            citation_slots.append({
                "citation_id": f"cit-{len(citation_slots) + 1:04d}",
                "kind": "numeric",
                "locator": h["locator"],
                "line_index": h["line_index"],
                "char_start": h["char_start"],
                "char_end": h["char_end"],
                "occurrence_index": occ_counter[key_t],
                "label": str(lbl),
                "raw": h["raw"],
                "sentence_text": h["sentence_text"],
                "preceding_clause": h["preceding_clause"],
                "identity_status": rm.get("identity_status", "no_library" if not records else "unmatched"),
                "candidate_source_ids": rm.get("candidate_source_ids", []),
            })

    lib_by_key: Dict[str, List[Dict[str, object]]] = {}
    for rec in records:
        lib_by_key.setdefault(str(rec["key"]), []).append(rec)

    for h in keyed:
        if h.get("is_nocite_all"):
            continue
        for k in h["keys"]:
            key_t = (str(h["locator"]), "keyed", str(k))
            occ_counter[key_t] = occ_counter.get(key_t, 0) + 1
            matched = lib_by_key.get(str(k), [])
            citation_slots.append({
                "citation_id": f"cit-{len(citation_slots) + 1:04d}",
                "kind": "keyed",
                "locator": h["locator"],
                "line_index": h["line_index"],
                "char_start": h["char_start"],
                "char_end": h["char_end"],
                "occurrence_index": occ_counter[key_t],
                "key": str(k),
                "raw": h["raw"],
                "sentence_text": h["sentence_text"],
                "preceding_clause": h["preceding_clause"],
                "identity_status": "unique" if len(matched) == 1 else ("ambiguous" if len(matched) > 1 else "unmatched"),
                "candidate_source_ids": [m["source_id"] for m in matched],
            })

    ms_ref_records = [e["parsed_record"] for e in all_entries if "parsed_record" in e]
    ay_target_records = list(records) if records else ms_ref_records
    ay_analysis = match_author_year_citations(ay_hits, ay_target_records) if ay_hits else {
        "matches": [], "unmatched": [], "disambiguation_needed": []
    }
    ay_match_iter = iter(ay_analysis["matches"])
    for h in ay_hits:
        for item in h["items"]:
            am = next(ay_match_iter, {})
            tag = f"{item['author_raw']} ({item['year']}{item['year_suffix']})"
            key_t = (str(h["locator"]), "author_year", tag)
            occ_counter[key_t] = occ_counter.get(key_t, 0) + 1
            citation_slots.append({
                "citation_id": f"cit-{len(citation_slots) + 1:04d}",
                "kind": "author_year",
                "locator": h["locator"],
                "line_index": h["line_index"],
                "char_start": h["char_start"],
                "char_end": h["char_end"],
                "occurrence_index": occ_counter[key_t],
                "label": tag,
                "raw": h["raw"],
                "sentence_text": h["sentence_text"],
                "preceding_clause": h["preceding_clause"],
                "identity_status": am.get("status", "no_library" if not ay_target_records else "unmatched"),
                "candidate_source_ids": [c["source_id"] for c in am.get("candidates", [])],
            })

    # Structural integrity issues
    issues: List[Dict[str, object]] = []

    def add_issue(code: str, severity: str, message: str, **extra: object) -> None:
        issues.append({"code": code, "severity": severity, "message": message, **extra})

    if len(sections) > 1:
        add_issue(
            "multiple_reference_sections",
            "warning",
            f"Detected {len(sections)} reference sections; automatic global renumbering requires scoping.",
            sections=[{"heading": s["heading"], "start_line": int(s["start"]) + 1} for s in sections],
        )

    numeric_ref_entries = [e for e in primary_entries if e["kind"] == "numeric"]
    cited_labels = list(dict.fromkeys(lbl for h in numeric for lbl in h["labels"]))
    ref_labels = [str(e["label"]) for e in numeric_ref_entries]
    ref_set = set(ref_labels)
    cited_set = set(cited_labels)

    if numeric and not sections:
        add_issue("reference_section_not_found", "error", "Numeric citations found in body, but no reference section was detected.")
    dangling = sorted(cited_set - ref_set, key=int) if sections and numeric_ref_entries else []
    if dangling:
        add_issue("dangling_numeric_citations", "error", "Cited numbers are missing from the reference list.", labels=dangling)
    uncited = sorted(ref_set - cited_set, key=int) if numeric_ref_entries else []
    if uncited:
        add_issue("uncited_reference_entries", "warning", "Reference-list entries are not cited in body/captions/appendices.", labels=uncited)
    dup_ref_nums = sorted({lbl for lbl in ref_labels if ref_labels.count(lbl) > 1}, key=int)
    if dup_ref_nums:
        add_issue("duplicate_reference_numbers", "error", "Reference-list numbers appear more than once.", labels=dup_ref_nums)
    expected_seq = [str(i) for i in range(1, len(ref_labels) + 1)]
    if ref_labels and ref_labels != expected_seq:
        add_issue("reference_numbers_not_continuous", "warning", "Reference-list numbers are not continuous 1..N.", observed=ref_labels, expected=expected_seq)
    if cited_labels and cited_labels != [str(i) for i in range(1, len(cited_labels) + 1)]:
        add_issue("not_first_appearance_order", "warning", "First-appearance citation order differs from 1..N.", observed=cited_labels)

    # Keyed checks (TeX \bibitem + external libraries)
    bibitem_keys = [str(e["label"]) for e in all_entries if e["kind"] == "bibitem"]
    library_keys = [str(r["key"]) for r in records]
    available_keys = set(library_keys) | set(bibitem_keys)
    cited_keys = [k for h in keyed if not h.get("is_nocite_all") for k in h["keys"]]
    if cited_keys and available_keys:
        missing_keys = sorted(set(cited_keys) - available_keys)
        if missing_keys:
            add_issue("missing_bibliography_keys", "error", "Cited keys not found in libraries or \\bibitem entries.", keys=missing_keys)
    dup_lib_keys = sorted({k for k in library_keys if library_keys.count(k) > 1})
    if dup_lib_keys:
        add_issue("duplicate_bibliography_keys", "error", "Duplicate keys across loaded libraries; use source_id for unique identity.", keys=dup_lib_keys)
    if ay_analysis["unmatched"] and ay_target_records:
        add_issue(
            "unmatched_author_year_citations",
            "error" if (not records and ms_ref_records) else "warning",
            f"{len(ay_analysis['unmatched'])} author-year citations could not be matched to the reference list/library.",
            samples=[u["raw"] for u in ay_analysis["unmatched"][:10]],
        )
    if ay_analysis["disambiguation_needed"]:
        add_issue(
            "author_year_disambiguation_needed",
            "warning",
            "Multiple distinct works share first author and year; verify a/b suffix disambiguation.",
            groups=ay_analysis["disambiguation_needed"],
        )

    # Closed-loop checks for unnumbered author-year reference lists inside the manuscript
    unnumbered_entries = [e for e in primary_entries if e["kind"] == "unnumbered"]
    if unnumbered_entries and ay_hits:
        ms_ay_check = match_author_year_citations(ay_hits, [e["parsed_record"] for e in unnumbered_entries])
        cited_ms_sids = {c["source_id"] for m in ms_ay_check["matches"] for c in m.get("candidates", [])}
        uncited_ay = [
            {"label": e["label"], "line": int(e["line_index"]) + 1, "first_author": e["parsed"]["first_author_full"], "year": e["parsed"]["year"]}
            for e in unnumbered_entries
            if e["parsed_record"]["source_id"] not in cited_ms_sids
        ]
        if uncited_ay:
            add_issue(
                "uncited_author_year_entries",
                "warning",
                f"{len(uncited_ay)} unnumbered reference-list entries are not cited in the manuscript body.",
                entries=uncited_ay,
            )
        # Alphabetical order check for Latin unnumbered lists
        latin_keys = [
            (str(e["parsed"]["first_author"] or ""), str(e["parsed"]["year"] or ""), str(e["label"]))
            for e in unnumbered_entries
            if e["parsed"].get("language") == "en" and e["parsed"].get("first_author")
        ]
        if len(latin_keys) >= 2 and [k[:2] for k in latin_keys] != sorted(k[:2] for k in latin_keys):
            add_issue(
                "reference_list_not_alphabetical",
                "warning",
                "Unnumbered English reference-list entries are not in alphabetical (first_author, year) order.",
                observed=[f"{a} ({y})" for a, y, _ in latin_keys],
            )

    unresolved_bib = [
        {"record_id": r["record_id"], "key": r["key"], "unresolved_fields": r["unresolved_fields"]}
        for r in records if r.get("unresolved_fields")
    ]
    if unresolved_bib:
        add_issue("unresolved_bibtex_macros", "warning", "Some BibTeX fields reference undefined @string macros.", entries=unresolved_bib)

    dup_fields_bib = [
        {"record_id": r["record_id"], "key": r["key"], "duplicate_fields": r["duplicate_fields"]}
        for r in records if r.get("duplicate_fields")
    ]
    if dup_fields_bib:
        add_issue("duplicate_bibtex_fields", "warning", "Some BibTeX entries define the same field multiple times.", entries=dup_fields_bib)

    placement_warnings = diagnose_placement(lines, masked, locators, excluded, numeric, keyed, ay_hits)

    return {
        "manuscript": str(path),
        "read_mode": mode,
        "docx_meta": extra_meta if mode == "docx" else None,
        "summary": {
            "numeric_citation_instances": len(numeric),
            "keyed_citation_instances": len(keyed),
            "author_year_citation_instances": len(ay_hits),
            "total_citation_slots": len(citation_slots),
            "unique_numeric_labels_cited": len(cited_set),
            "reference_sections": len(sections),
            "reference_entries": len(all_entries),
            "library_records": len(records),
            "issue_count": len(issues),
            "error_count": sum(1 for i in issues if i["severity"] == "error"),
            "placement_warning_count": len(placement_warnings),
        },
        "first_appearance_numeric_labels": cited_labels,
        "citation_slots": citation_slots,
        "numeric_citations": numeric,
        "keyed_citations": keyed,
        "author_year_citations": ay_hits,
        "author_year_analysis": ay_analysis,
        "reference_entries": [
            {
                "label": e["label"],
                "kind": e["kind"],
                "line": int(e["line_index"]) + 1,
                "text": e["text"],
                "parsed": e["parsed"],
            }
            for e in all_entries
        ],
        "reference_library_matches": ref_matches,
        "manuscript_reference_records": ms_ref_records,
        "issues": issues,
        "placement_warnings": placement_warnings,
    }
