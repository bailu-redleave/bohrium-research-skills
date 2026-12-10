#!/usr/bin/env python3
"""Publication-grade reference formatter & lossless structured library converter.

Supported targets:
- Formatted styles: gbt7714 (顺序编码制), gbt7714-ay (著者—出版年制), apa7, ieee, vancouver
- Structured formats: bibtex, ris, endnote, csl-json

Features:
- Accurate GB/T 7714-2015 rules (Chinese vs English author formatting, max 3 + '等'/'et al.',
  document type codes [J]/[M]/[C]//[D]/[R]/[S]/[P]/[EB/OL], half-width punctuation)
- Accurate APA 7th rules (alphabetical sort, 2020a/2020b disambiguation, up to 20 authors,
  italicized journal & volume, https://doi.org/ without trailing period)
- Accurate IEEE & Vancouver styles
- Missing core field diagnostics per target standard (never fabricates missing fields)
- Order synchronization from number_map.json or audit.json
"""

from __future__ import annotations

import json
import re
from typing import Dict, List, Optional, Sequence, Tuple

from .common import CitationToolError, alnum_norm, clean_field, contains_cjk


# ---------- Author formatting per standard ----------

def _fmt_author_gbt(author: Dict[str, object]) -> str:
    if author.get("is_corporate") or author.get("is_cjk"):
        return str(author["raw"])
    family = str(author.get("family") or author["raw"]).upper()
    initials = str(author.get("initials") or "").upper()
    return f"{family} {initials}".strip() if initials else family


def _fmt_authors_gbt(authors: Sequence[Dict[str, object]], is_zh: bool) -> str:
    if not authors:
        return ""
    formatted = [_fmt_author_gbt(a) for a in authors[:3]]
    if len(authors) > 3:
        suffix = ", 等" if is_zh else ", et al"
        return ", ".join(formatted) + suffix
    return ", ".join(formatted)


def _fmt_author_apa(author: Dict[str, object]) -> str:
    if author.get("is_corporate") or author.get("is_cjk"):
        return str(author["raw"])
    family = str(author.get("family") or author["raw"])
    initials = str(author.get("initials") or "")
    if initials:
        dotted = " ".join(f"{ch}." for ch in initials)
        return f"{family}, {dotted}"
    return family


def _fmt_authors_apa(authors: Sequence[Dict[str, object]]) -> str:
    if not authors:
        return ""
    formatted = [_fmt_author_apa(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) <= 20:
        return ", ".join(formatted[:-1]) + ", & " + formatted[-1]
    return ", ".join(formatted[:19]) + ", ... " + formatted[-1]


def _fmt_author_ieee(author: Dict[str, object]) -> str:
    if author.get("is_corporate") or author.get("is_cjk"):
        return str(author["raw"])
    family = str(author.get("family") or author["raw"])
    initials = str(author.get("initials") or "")
    if initials:
        dotted = " ".join(f"{ch}." for ch in initials)
        return f"{dotted} {family}"
    return family


def _fmt_authors_ieee(authors: Sequence[Dict[str, object]]) -> str:
    if not authors:
        return ""
    if len(authors) >= 7:
        return _fmt_author_ieee(authors[0]) + " et al."
    formatted = [_fmt_author_ieee(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]} and {formatted[1]}"
    return ", ".join(formatted[:-1]) + ", and " + formatted[-1]


def _fmt_author_vancouver(author: Dict[str, object]) -> str:
    if author.get("is_corporate") or author.get("is_cjk"):
        return str(author["raw"])
    family = str(author.get("family") or author["raw"])
    initials = str(author.get("initials") or "")
    return f"{family} {initials}".strip() if initials else family


def _fmt_authors_vancouver(authors: Sequence[Dict[str, object]]) -> str:
    if not authors:
        return ""
    if len(authors) > 6:
        return ", ".join(_fmt_author_vancouver(a) for a in authors[:6]) + ", et al"
    return ", ".join(_fmt_author_vancouver(a) for a in authors)


# ---------- Document type & missing-field diagnostics ----------

_GBT_DOC_CODES: Dict[str, str] = {
    "article": "J",
    "inproceedings": "C",
    "conference": "C",
    "book": "M",
    "incollection": "M",
    "inbook": "M",
    "phdthesis": "D",
    "mastersthesis": "D",
    "techreport": "R",
    "standard": "S",
    "patent": "P",
    "online": "EB/OL",
    "misc": "EB/OL",
}

_CSL_TYPES: Dict[str, str] = {
    "article": "article-journal",
    "inproceedings": "paper-conference",
    "book": "book",
    "incollection": "chapter",
    "phdthesis": "thesis",
    "mastersthesis": "thesis",
    "techreport": "report",
    "standard": "standard",
    "patent": "patent",
    "online": "webpage",
    "misc": "article",
}

_RIS_TYPES: Dict[str, str] = {
    "article": "JOUR",
    "inproceedings": "CONF",
    "book": "BOOK",
    "incollection": "CHAP",
    "phdthesis": "THES",
    "mastersthesis": "THES",
    "techreport": "RPRT",
    "standard": "STD",
    "patent": "PAT",
    "online": "ELEC",
    "misc": "GEN",
}


def check_missing_fields(rec: Dict[str, object], style: str) -> List[str]:
    etype = str(rec.get("entry_type_canonical") or "article")
    missing: List[str] = []
    if not rec.get("authors"):
        missing.append("author")
    if not rec.get("title"):
        missing.append("title")
    if not rec.get("year"):
        missing.append("year")
    if etype == "article" and not rec.get("is_preprint"):
        if not rec.get("container"):
            missing.append("journal")
        if not rec.get("volume"):
            missing.append("volume")
        if not rec.get("pages") and not rec.get("doi"):
            missing.append("pages_or_doi")
    elif etype == "inproceedings":
        if not rec.get("container"):
            missing.append("booktitle")
        if style in {"gbt7714", "gbt7714-ay"} and not rec.get("pages"):
            missing.append("pages")
    elif etype == "book":
        if not rec.get("publisher"):
            missing.append("publisher")
        if style in {"gbt7714", "gbt7714-ay"} and not rec.get("place"):
            missing.append("place")
    elif etype in {"phdthesis", "mastersthesis"}:
        if not rec.get("publisher"):
            missing.append("school_or_institution")
    elif etype == "online" or rec.get("is_preprint"):
        if not rec.get("url") and not rec.get("doi") and not rec.get("arxiv_id"):
            missing.append("url_or_doi")
    return missing


# ---------- Same-author same-year disambiguation (2020a, 2020b) ----------

def _apa_title_sort_key(title_norm: str) -> str:
    """APA 7 title sort key: ignore leading English articles 'a ', 'an ', 'the '."""
    return re.sub(r"^(?:a|an|the)\s+", "", (title_norm or "").strip(), flags=re.IGNORECASE)


def compute_year_suffixes(records: Sequence[Dict[str, object]]) -> Dict[str, str]:
    """Assign 'a', 'b', ... suffixes when multiple works share the same first author and year."""
    groups: Dict[Tuple[str, str], List[Dict[str, object]]] = {}
    for rec in records:
        fa = str(rec.get("first_author") or "")
        yr = str(rec.get("year") or "")
        if fa and yr:
            groups.setdefault((fa, yr), []).append(rec)
    suffixes: Dict[str, str] = {}
    for group in groups.values():
        if len(group) <= 1:
            continue
        ordered = sorted(group, key=lambda r: (_apa_title_sort_key(str(r.get("title_normalized") or "")), str(r.get("key") or "")))
        for idx, rec in enumerate(ordered):
            suffixes[str(rec["source_id"])] = chr(ord("a") + (idx % 26))
    return suffixes


def _em(text: str, markup: str = "markdown") -> str:
    if not text:
        return ""
    if markup == "html":
        return f"<em>{text}</em>"
    if markup == "plain":
        return text
    return f"*{text}*"


def format_inline_author_year(
    rec: Dict[str, object],
    style: str = "apa7",
    year_suffix: str = "",
    narrative: bool = False,
) -> str:
    """Format a single in-text author-year citation fragment (e.g., 'Smith et al., 2020a' or '张伟等, 2024')."""
    authors = rec.get("authors") or []
    is_zh = rec.get("language") == "zh" or contains_cjk(str(rec.get("title") or ""))
    year = (str(rec.get("year") or "n.d.") + year_suffix) if rec.get("year") else "n.d."

    def _short_name(a: Dict[str, object]) -> str:
        if a.get("is_corporate") or a.get("is_cjk"):
            return str(a["raw"])
        return str(a.get("family") or a["raw"])

    if not authors:
        auth_txt = str(rec.get("key") or "Unknown")
    elif len(authors) == 1:
        auth_txt = _short_name(authors[0])
    elif len(authors) == 2:
        if is_zh:
            conj = "和"
        elif narrative or style == "gbt7714-ay":
            conj = " and "
        else:
            conj = " & "
        auth_txt = f"{_short_name(authors[0])}{conj}{_short_name(authors[1])}"
    else:
        auth_txt = f"{_short_name(authors[0])}等" if is_zh else f"{_short_name(authors[0])} et al."

    if narrative:
        return f"{auth_txt} ({year})"
    return f"{auth_txt}, {year}"


# ---------- Single-record text formatters ----------

def format_gbt7714(
    rec: Dict[str, object],
    index: Optional[int],
    author_year_mode: bool = False,
    year_suffix: str = "",
) -> str:
    authors = rec.get("authors") or []
    is_zh = rec.get("language") == "zh" or contains_cjk(str(rec.get("title") or ""))
    etype = str(rec.get("entry_type_canonical") or "article")
    title = str(rec.get("title") or "").rstrip(".。")
    year = str(rec.get("year") or "") + year_suffix
    container = str(rec.get("container") or "").rstrip(".。")
    vol = str(rec.get("volume") or "")
    num = str(rec.get("number") or "")
    pages = str(rec.get("pages") or "")
    publisher = str(rec.get("publisher") or "")
    place = str(rec.get("place") or "")
    doi = str(rec.get("doi") or "")
    url = str(rec.get("url") or "")
    arxiv = str(rec.get("arxiv_id") or "")
    fields = rec.get("fields") or {}
    editor = str(fields.get("editor") or "")
    urldate = str(fields.get("urldate") or fields.get("accessed") or "").strip()

    code = _GBT_DOC_CODES.get(etype, "J")
    if rec.get("is_preprint"):
        code = "EB/OL"
    elif code == "J" and not vol and not pages and (url or doi):
        code = "J/OL"

    parts: List[str] = []
    auth_str = _fmt_authors_gbt(authors, is_zh=is_zh)
    if author_year_mode:
        if auth_str:
            parts.append(f"{auth_str}, {year}." if year else f"{auth_str}.")
        elif year:
            parts.append(f"{year}.")
    else:
        if auth_str:
            parts.append(auth_str + ".")

    if etype == "inproceedings":
        title_seg = f"{title}[{code}]//"
        if editor:
            title_seg += f"{editor}. "
        if container:
            title_seg += f"{container}."
        parts.append(title_seg.strip())
        pub_seg = _gbt_pub_tail(place, publisher, year if not author_year_mode else "", pages)
        if pub_seg:
            parts.append(pub_seg)
    elif etype in {"incollection", "inbook"}:
        title_seg = f"{title}[M]//"
        if editor:
            title_seg += f"{editor}. "
        if container:
            title_seg += f"{container}."
        parts.append(title_seg.strip())
        pub_seg = _gbt_pub_tail(place, publisher, year if not author_year_mode else "", pages)
        if pub_seg:
            parts.append(pub_seg)
    elif etype == "book":
        parts.append(f"{title}[M].")
        pub_seg = _gbt_pub_tail(place, publisher, year if not author_year_mode else "", pages)
        if pub_seg:
            parts.append(pub_seg)
    elif etype == "patent":
        pat_num = str(fields.get("patent_number") or num or "").strip()
        parts.append(f"{title}: {pat_num}[P]." if pat_num else f"{title}[P].")
        if year and not author_year_mode:
            parts.append(f"{year}.")
    elif etype == "standard":
        std_num = str(fields.get("standard_number") or num or "").strip()
        parts.append(f"{title}: {std_num}[S]." if std_num else f"{title}[S].")
        pub_seg = _gbt_pub_tail(place, publisher, year if not author_year_mode else "", pages)
        if pub_seg:
            parts.append(pub_seg)
    elif etype in {"phdthesis", "mastersthesis"}:
        parts.append(f"{title}[D].")
        pub_seg = _gbt_pub_tail(place, publisher, year if not author_year_mode else "", pages)
        if pub_seg:
            parts.append(pub_seg)
    elif code == "EB/OL":
        parts.append(f"{title}[EB/OL].")
        access_seg = f"[{urldate}]" if urldate else ""
        if container:
            yr_part = f", {year}" if (year and not author_year_mode) else ""
            parts.append(f"{container}{yr_part}{access_seg}.")
        elif year and not author_year_mode:
            parts.append(f"({year}){access_seg}.")
        elif access_seg:
            parts.append(f"{access_seg}.")
        if arxiv and not url and not doi:
            parts.append(f"https://arxiv.org/abs/{arxiv}.")
        elif url:
            parts.append(url.rstrip(".") + ".")
    else:
        parts.append(f"{title}[{code}].")
        j_tail = ""
        if container:
            j_tail += container
        if year and not author_year_mode:
            j_tail += (", " if j_tail else "") + year
        if vol:
            j_tail += (", " if j_tail else "") + vol + (f"({num})" if num else "")
        elif num:
            j_tail += f"({num})"
        if pages:
            j_tail += f": {pages}"
        if code == "J/OL" and urldate:
            j_tail += f"[{urldate}]"
        if j_tail:
            parts.append(j_tail + ".")

    if doi:
        parts.append(f"DOI: {doi}.")
    elif url and code != "EB/OL":
        parts.append(url.rstrip(".") + ".")

    body = " ".join(p for p in parts if p)
    if index is not None and not author_year_mode:
        return f"[{index}] {body}"
    return body


def _gbt_pub_tail(place: str, publisher: str, year: str, pages: str) -> str:
    seg = ""
    if place and publisher:
        seg = f"{place}: {publisher}"
    elif publisher:
        seg = publisher
    elif place:
        seg = place
    if year:
        seg += (", " if seg else "") + year
    if pages:
        seg += f": {pages}"
    return seg + "." if seg else ""


def format_apa7(rec: Dict[str, object], year_suffix: str = "", markup: str = "markdown") -> str:
    authors = rec.get("authors") or []
    etype = str(rec.get("entry_type_canonical") or "article")
    title = str(rec.get("title") or "").rstrip(".。")
    year = str(rec.get("year") or "")
    yr_display = f"({year}{year_suffix})." if year else "(n.d.)."
    container = str(rec.get("container") or "").rstrip(".。")
    vol = str(rec.get("volume") or "")
    num = str(rec.get("number") or "")
    pages = str(rec.get("pages") or "").replace("-", "–")
    publisher = str(rec.get("publisher") or "")
    doi = str(rec.get("doi") or "")
    url = str(rec.get("url") or "")
    arxiv = str(rec.get("arxiv_id") or "")

    parts: List[str] = []
    auth_str = _fmt_authors_apa(authors)
    if auth_str:
        parts.append(auth_str.rstrip(".") + ".")
    parts.append(yr_display)

    if etype == "book":
        parts.append(f"{_em(title, markup)}.")
        if publisher:
            parts.append(f"{publisher}.")
    elif etype == "inproceedings":
        parts.append(f"{title}.")
        if container:
            seg = f"In {_em(container, markup)}"
            if pages:
                seg += f" (pp. {pages})"
            parts.append(seg + ".")
        if publisher:
            parts.append(f"{publisher}.")
    elif rec.get("is_preprint"):
        parts.append(f"{title}.")
        if arxiv:
            parts.append(f"{_em('arXiv', markup)}.")
        elif container:
            parts.append(f"{_em(container, markup)}.")
    else:
        parts.append(f"{title}.")
        if container:
            seg = _em(container, markup)
            if vol:
                seg += f", {_em(vol, markup)}" + (f"({num})" if num else "")
            elif num:
                seg += f", ({num})"
            if pages:
                seg += f", {pages}"
            parts.append(seg + ".")
        elif publisher:
            parts.append(f"{publisher}.")

    # APA 7th: NO trailing period after DOI or URL
    if doi:
        parts.append(f"https://doi.org/{doi}")
    elif arxiv:
        parts.append(f"https://arxiv.org/abs/{arxiv}")
    elif url:
        parts.append(url)
    return " ".join(p for p in parts if p)


def format_ieee(rec: Dict[str, object], index: int, markup: str = "markdown") -> str:
    authors = rec.get("authors") or []
    etype = str(rec.get("entry_type_canonical") or "article")
    title = str(rec.get("title") or "").rstrip(".。,")
    year = str(rec.get("year") or "")
    container = str(rec.get("container") or "").rstrip(".。,")
    vol = str(rec.get("volume") or "")
    num = str(rec.get("number") or "")
    pages = str(rec.get("pages") or "").replace("-", "–")
    publisher = str(rec.get("publisher") or "")
    doi = str(rec.get("doi") or "")

    parts: List[str] = []
    auth_str = _fmt_authors_ieee(authors)
    if auth_str:
        parts.append(auth_str + ",")
    if etype == "book":
        parts.append(f"{_em(title, markup)}.")
        if publisher:
            parts.append(f"{publisher},")
    else:
        parts.append(f'"{title},"')
        if container:
            prefix = "in " if etype == "inproceedings" else ""
            parts.append(f"{prefix}{_em(container, markup)},")
    if vol:
        parts.append(f"vol. {vol},")
    if num:
        parts.append(f"no. {num},")
    if pages:
        parts.append(f"pp. {pages},")
    if year:
        parts.append(f"{year}.")
    elif parts:
        parts[-1] = parts[-1].rstrip(",") + "."
    if doi:
        parts.append(f"doi: {doi}.")
    return f"[{index}] " + " ".join(parts)


def format_vancouver(rec: Dict[str, object], index: int) -> str:
    authors = rec.get("authors") or []
    title = str(rec.get("title") or "").rstrip(".。")
    year = str(rec.get("year") or "")
    container = str(rec.get("container") or "").rstrip(".。")
    vol = str(rec.get("volume") or "")
    num = str(rec.get("number") or "")
    pages = str(rec.get("pages") or "")
    doi = str(rec.get("doi") or "")

    parts: List[str] = []
    auth_str = _fmt_authors_vancouver(authors)
    if auth_str:
        parts.append(auth_str + ".")
    if title:
        parts.append(title + ".")
    pub = container + "." if container else ""
    date_vol = year
    if vol:
        date_vol += (";" if date_vol else "") + vol + (f"({num})" if num else "")
    elif num:
        date_vol += (";" if date_vol else "") + f"({num})"
    if pages:
        date_vol += f":{pages}"
    if date_vol:
        pub = (pub + " " + date_vol).strip() + "."
    if pub:
        parts.append(pub)
    if doi:
        parts.append(f"doi:{doi}")
    return f"{index}. " + " ".join(parts)


# ---------- Structured Format Exporters (BibTeX lossless, RIS, EndNote, CSL-JSON) ----------

def export_bibtex(records: Sequence[Dict[str, object]]) -> str:
    blocks: List[str] = []
    for rec in records:
        etype = str(rec.get("entry_type_canonical") or "misc")
        if etype == "online":
            etype = "misc"
        key = re.sub(r"[^A-Za-z0-9_.:-]", "_", str(rec.get("key") or rec.get("record_id") or "ref"))
        fields = dict(rec.get("fields") or {})
        ordered_keys = [
            "author", "editor", "title", "journal", "booktitle", "year", "month",
            "volume", "number", "pages", "edition", "series", "publisher", "school",
            "institution", "address", "doi", "eprint", "archiveprefix", "pmid",
            "issn", "isbn", "url", "urldate", "language", "keywords", "note", "abstract",
        ]
        lines = [f"@{etype}{{{key},"]
        emitted = set()
        for k in ordered_keys:
            val = str(fields.get(k) or "").strip()
            if val:
                lines.append(f"  {k} = {{{val}}},")
                emitted.add(k)
        # Preserve ALL remaining custom fields losslessly in deterministic order
        for k in sorted(fields):
            if k in emitted or k in {"alt_title", "preprint_doi"}:
                continue
            val = str(fields.get(k) or "").strip()
            if val and re.fullmatch(r"[A-Za-z][A-Za-z0-9_:-]*", str(k)):
                lines.append(f"  {k} = {{{val}}},")
                emitted.add(k)
        if rec.get("alternate_titles"):
            alt = "; ".join(str(t) for t in rec["alternate_titles"])
            lines.append(f"  alt_title = {{{alt}}},")
        if rec.get("preprint_dois"):
            lines.append(f"  preprint_doi = {{{'; '.join(rec['preprint_dois'])}}},")
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_ris(records: Sequence[Dict[str, object]]) -> str:
    blocks: List[str] = []
    for rec in records:
        etype = str(rec.get("entry_type_canonical") or "misc")
        ty = _RIS_TYPES.get(etype, "GEN")
        lines = [f"TY  - {ty}"]
        if rec.get("key"):
            lines.append(f"ID  - {rec['key']}")
        for a in rec.get("authors") or []:
            if a.get("is_corporate") or a.get("is_cjk"):
                lines.append(f"AU  - {a['raw']}")
            else:
                fam = a.get("family", "")
                giv = a.get("given", "")
                lines.append(f"AU  - {fam}, {giv}" if giv else f"AU  - {fam}")
        if rec.get("title"):
            lines.append(f"TI  - {rec['title']}")
        if rec.get("container"):
            tag = "T2" if etype in {"inproceedings", "incollection"} else "JF"
            lines.append(f"{tag}  - {rec['container']}")
        if rec.get("year"):
            lines.append(f"PY  - {rec['year']}")
        if rec.get("volume"):
            lines.append(f"VL  - {rec['volume']}")
        if rec.get("number"):
            lines.append(f"IS  - {rec['number']}")
        if rec.get("page_start"):
            lines.append(f"SP  - {rec['page_start']}")
        if rec.get("page_end"):
            lines.append(f"EP  - {rec['page_end']}")
        if rec.get("publisher"):
            lines.append(f"PB  - {rec['publisher']}")
        if rec.get("place"):
            lines.append(f"CY  - {rec['place']}")
        if rec.get("doi"):
            lines.append(f"DO  - {rec['doi']}")
        if rec.get("issn"):
            lines.append(f"SN  - {rec['issn']}")
        elif rec.get("isbn"):
            lines.append(f"SN  - {rec['isbn']}")
        if rec.get("url"):
            lines.append(f"UR  - {rec['url']}")
        if rec.get("abstract"):
            lines.append(f"AB  - {rec['abstract']}")
        if rec.get("language") and rec["language"] != "unknown":
            lines.append(f"LA  - {rec['language']}")
        lines.append("ER  - ")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_endnote(records: Sequence[Dict[str, object]]) -> str:
    type_names = {
        "article": "Journal Article", "inproceedings": "Conference Paper",
        "book": "Book", "incollection": "Book Section", "phdthesis": "Thesis",
        "techreport": "Report", "online": "Web Page", "misc": "Generic",
    }
    blocks: List[str] = []
    for rec in records:
        etype = str(rec.get("entry_type_canonical") or "misc")
        lines = [f"%0 {type_names.get(etype, 'Generic')}"]
        for a in rec.get("authors") or []:
            lines.append(f"%A {a['raw']}")
        if rec.get("title"):
            lines.append(f"%T {rec['title']}")
        if rec.get("container"):
            lines.append(f"%{'B' if etype in {'inproceedings', 'incollection'} else 'J'} {rec['container']}")
        if rec.get("year"):
            lines.append(f"%D {rec['year']}")
        if rec.get("volume"):
            lines.append(f"%V {rec['volume']}")
        if rec.get("number"):
            lines.append(f"%N {rec['number']}")
        if rec.get("pages"):
            lines.append(f"%P {rec['pages']}")
        if rec.get("publisher"):
            lines.append(f"%I {rec['publisher']}")
        if rec.get("place"):
            lines.append(f"%C {rec['place']}")
        if rec.get("doi"):
            lines.append(f"%R {rec['doi']}")
        if rec.get("url"):
            lines.append(f"%U {rec['url']}")
        if rec.get("key"):
            lines.append(f"%F {rec['key']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_csl_json(records: Sequence[Dict[str, object]]) -> List[Dict[str, object]]:
    items: List[Dict[str, object]] = []
    for rec in records:
        etype = str(rec.get("entry_type_canonical") or "article")
        item: Dict[str, object] = {
            "id": rec.get("key") or rec.get("record_id"),
            "type": _CSL_TYPES.get(etype, "article-journal"),
        }
        if rec.get("title"):
            item["title"] = rec["title"]
        csl_authors: List[Dict[str, str]] = []
        for a in rec.get("authors") or []:
            if a.get("is_corporate") or a.get("is_cjk"):
                csl_authors.append({"literal": str(a["raw"])})
            else:
                entry = {"family": str(a.get("family") or a["raw"])}
                if a.get("given"):
                    entry["given"] = str(a["given"])
                csl_authors.append(entry)
        if csl_authors:
            item["author"] = csl_authors
        if rec.get("year") and str(rec["year"]).isdigit():
            item["issued"] = {"date-parts": [[int(rec["year"])]]}
        if rec.get("container"):
            item["container-title"] = rec["container"]
        if rec.get("volume"):
            item["volume"] = rec["volume"]
        if rec.get("number"):
            item["issue"] = rec["number"]
        if rec.get("pages"):
            item["page"] = rec["pages"]
        if rec.get("publisher"):
            item["publisher"] = rec["publisher"]
        if rec.get("place"):
            item["publisher-place"] = rec["place"]
        if rec.get("doi"):
            item["DOI"] = rec["doi"]
        if rec.get("url"):
            item["URL"] = rec["url"]
        if rec.get("issn"):
            item["ISSN"] = rec["issn"]
        if rec.get("isbn"):
            item["ISBN"] = rec["isbn"]
        if rec.get("pmid"):
            item["PMID"] = rec["pmid"]
        if rec.get("language") and rec["language"] != "unknown":
            item["language"] = rec["language"]
        items.append(item)
    return items


# ---------- Unified Format Dispatcher ----------

def format_library(
    records: Sequence[Dict[str, object]],
    style: str,
    order_keys: Optional[Sequence[str]] = None,
    markup: str = "markdown",
) -> Dict[str, object]:
    """Format or convert records into the target style, returning rendered text + missing-field audit."""
    ordered = list(records)
    if order_keys:
        by_key = {str(r["key"]): r for r in ordered}
        by_sid = {str(r["source_id"]): r for r in ordered}
        by_rid = {str(r["record_id"]): r for r in ordered}
        reordered: List[Dict[str, object]] = []
        used: set[str] = set()
        for tok in order_keys:
            rec = by_key.get(tok) or by_sid.get(tok) or by_rid.get(tok)
            if rec and str(rec["source_id"]) not in used:
                reordered.append(rec)
                used.add(str(rec["source_id"]))
        for rec in ordered:
            if str(rec["source_id"]) not in used:
                reordered.append(rec)
        ordered = reordered
    elif style in {"apa7", "gbt7714-ay"}:
        # Alphabetical by first author -> year -> title (Chinese entries grouped cleanly if mixed)
        ordered.sort(key=lambda r: (
            0 if r.get("language") == "zh" else 1,
            str(r.get("first_author") or ""),
            str(r.get("year") or ""),
            str(r.get("title_normalized") or ""),
        ))

    suffixes = compute_year_suffixes(ordered) if style in {"apa7", "gbt7714-ay"} else {}
    missing_report: List[Dict[str, object]] = []
    for rec in ordered:
        miss = check_missing_fields(rec, style)
        if miss:
            missing_report.append({
                "record_id": rec.get("record_id"),
                "source_id": rec.get("source_id"),
                "key": rec.get("key"),
                "title": rec.get("title"),
                "missing_fields": miss,
            })

    if style == "bibtex":
        rendered = export_bibtex(ordered)
    elif style == "ris":
        rendered = export_ris(ordered)
    elif style == "endnote":
        rendered = export_endnote(ordered)
    elif style == "csl-json":
        rendered = json.dumps(export_csl_json(ordered), ensure_ascii=False, indent=2) + "\n"
    elif style == "gbt7714":
        rendered = "\n".join(format_gbt7714(r, idx, author_year_mode=False) for idx, r in enumerate(ordered, 1)) + "\n"
    elif style == "gbt7714-ay":
        rendered = "\n".join(
            format_gbt7714(r, None, author_year_mode=True, year_suffix=suffixes.get(str(r["source_id"]), ""))
            for r in ordered
        ) + "\n"
    elif style == "apa7":
        rendered = "\n\n".join(
            format_apa7(r, year_suffix=suffixes.get(str(r["source_id"]), ""), markup=markup)
            for r in ordered
        ) + "\n"
    elif style == "ieee":
        rendered = "\n".join(format_ieee(r, idx, markup=markup) for idx, r in enumerate(ordered, 1)) + "\n"
    elif style == "vancouver":
        rendered = "\n".join(format_vancouver(r, idx) for idx, r in enumerate(ordered, 1)) + "\n"
    else:
        raise CitationToolError(f"Unsupported format style: {style}")

    return {
        "style": style,
        "markup": markup,
        "count": len(ordered),
        "ordered_records": ordered,
        "year_disambiguation_suffixes": suffixes,
        "records_with_missing_core_fields": missing_report,
        "rendered": rendered,
    }
