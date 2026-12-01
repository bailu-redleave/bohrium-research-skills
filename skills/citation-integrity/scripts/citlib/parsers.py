#!/usr/bin/env python3
"""Multi-format bibliography parser with content auto-detection.

Supports:
- BibTeX / BibLaTeX (.bib, .bibtex) with @string expansion & # concatenation
- RIS (.ris)
- EndNote Tagged (.enw, .endnote) & EndNote XML (.xml)
- CNKI RefWorks (.txt) & NoteExpress (.txt, .net)
- PubMed MEDLINE / NBIB (.nbib, .medline)
- CSL-JSON (.json)
- CSV / TSV bibliography tables (.csv, .tsv)
- Plain-text reference lists (GB/T 7714, APA, IEEE, Vancouver)
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

from .common import (
    CitationToolError,
    clean_field,
    compute_source_id,
    extract_year,
    is_preprint_record,
    normalize_arxiv,
    normalize_doi,
    normalize_isbn,
    normalize_pages,
    normalize_pmid,
    normalize_title,
    parse_author_name,
    plain_title,
    read_text,
    script_profile,
    split_authors,
)

STANDARD_BIBTEX_MONTHS: Dict[str, str] = {
    "jan": "January", "feb": "February", "mar": "March", "apr": "April",
    "may": "May", "jun": "June", "jul": "July", "aug": "August",
    "sep": "September", "oct": "October", "nov": "November", "dec": "December",
}

ENTRY_TYPE_NORMALIZE: Dict[str, str] = {
    "jour": "article", "ejour": "article", "journal article": "article", "j": "article",
    "conf": "inproceedings", "cpaper": "inproceedings", "conference paper": "inproceedings",
    "conference proceedings": "inproceedings", "c": "inproceedings",
    "book": "book", "m": "book", "chap": "incollection", "book section": "incollection",
    "thes": "phdthesis", "thesis": "phdthesis", "dissertation": "phdthesis", "d": "phdthesis",
    "rprt": "techreport", "report": "techreport", "r": "techreport",
    "std": "standard", "standard": "standard", "s": "standard",
    "pat": "patent", "patent": "patent", "p": "patent",
    "elec": "online", "web page": "online", "eb": "online", "eb/ol": "online",
    "article-journal": "article", "paper-conference": "inproceedings",
    "chapter": "incollection", "webpage": "online",
}


def base_record(source_path: str, source_format: str, key: str, line: int) -> Dict[str, object]:
    return {
        "record_id": "",
        "source_id": "",
        "source_path": source_path,
        "source_format": source_format,
        "source_line": line,
        "key": key,
        "entry_type": "",
        "fields": {},
        "unresolved_fields": [],
        "duplicate_fields": [],
    }


def finalize_record(record: Dict[str, object]) -> Dict[str, object]:
    fields = record["fields"]
    assert isinstance(fields, dict)
    raw_type = str(record.get("entry_type") or "").strip().casefold()
    record["entry_type_canonical"] = ENTRY_TYPE_NORMALIZE.get(raw_type, raw_type or "misc")

    title_raw = str(fields.get("title", ""))
    record["title"] = plain_title(title_raw)
    record["title_normalized"] = normalize_title(title_raw)

    # Extract DOI from doi, url, note, howpublished, or aid/lid fields
    doi = normalize_doi(str(fields.get("doi", "")))
    if not doi:
        for fallback in ("url", "note", "howpublished", "aid", "lid"):
            doi = normalize_doi(str(fields.get(fallback, "")))
            if doi:
                break
    record["doi"] = doi

    # Extract arXiv ID from eprint, arxiv, doi, url, journal, note
    arxiv = ""
    for candidate in (
        fields.get("arxiv", ""),
        fields.get("eprint", ""),
        fields.get("doi", ""),
        fields.get("url", ""),
        fields.get("journal", ""),
        fields.get("journaltitle", ""),
        fields.get("note", ""),
    ):
        arxiv = normalize_arxiv(str(candidate))
        if arxiv:
            break
    record["arxiv_id"] = arxiv

    pmid = normalize_pmid(str(fields.get("pmid", "")))
    record["pmid"] = pmid
    record["isbn"] = normalize_isbn(str(fields.get("isbn", "")))
    record["issn"] = clean_field(str(fields.get("issn", "")))

    year_raw = str(fields.get("year") or fields.get("date") or "")
    record["year"] = extract_year(year_raw)

    author_raw = str(fields.get("author") or fields.get("editor") or "")
    author_strings = split_authors(author_raw)
    parsed_authors = [parse_author_name(a) for a in author_strings]
    record["authors"] = parsed_authors
    record["first_author"] = str(parsed_authors[0]["family_norm"]) if parsed_authors else ""
    record["first_author_full"] = str(parsed_authors[0]["raw"]) if parsed_authors else ""

    container_raw = str(
        fields.get("journal")
        or fields.get("journaltitle")
        or fields.get("booktitle")
        or fields.get("container-title")
        or fields.get("series")
        or ""
    )
    record["container"] = plain_title(container_raw)
    record["volume"] = clean_field(str(fields.get("volume", "")))
    record["number"] = clean_field(str(fields.get("number") or fields.get("issue") or ""))
    p_start, p_end, p_norm = normalize_pages(str(fields.get("pages") or fields.get("page") or ""))
    record["pages"] = p_norm
    record["page_start"] = p_start
    record["page_end"] = p_end
    record["publisher"] = plain_title(str(fields.get("publisher") or fields.get("school") or fields.get("institution") or ""))
    record["place"] = plain_title(str(fields.get("address") or fields.get("location") or fields.get("publisher-place") or ""))
    record["url"] = clean_field(str(fields.get("url", "")))
    record["abstract"] = plain_title(str(fields.get("abstract", "")))

    lang_raw = str(fields.get("language") or fields.get("langid") or "").strip().casefold()
    profile = script_profile(str(record["title"]) + " " + str(record["first_author_full"]) + " " + str(record["container"]))
    if lang_raw.startswith(("zh", "chi", "cn")) or profile == "cjk":
        record["language"] = "zh"
    elif lang_raw.startswith(("en",)) or profile == "latin":
        record["language"] = "en"
    else:
        record["language"] = lang_raw or "unknown"

    record["is_preprint"] = is_preprint_record(record)
    record["source_id"] = compute_source_id(record)
    return record


# ---------- BibTeX / BibLaTeX parser with @string & # concatenation ----------

def _split_top_level(text: str, delimiter: str = ",") -> List[str]:
    parts: List[str] = []
    start = 0
    braces = 0
    brackets = 0
    parentheses = 0
    quoted = False
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"' and braces == 0:
            quoted = not quoted
            continue
        if quoted:
            continue
        if char == "{":
            braces += 1
        elif char == "}":
            braces = max(0, braces - 1)
        elif char == "[":
            brackets += 1
        elif char == "]":
            brackets = max(0, brackets - 1)
        elif char == "(":
            parentheses += 1
        elif char == ")":
            parentheses = max(0, parentheses - 1)
        elif char == delimiter and braces == 0 and brackets == 0 and parentheses == 0:
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


def _top_level_equal(text: str) -> int:
    braces = 0
    quoted = False
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"' and braces == 0:
            quoted = not quoted
        elif not quoted and char == "{":
            braces += 1
        elif not quoted and char == "}":
            braces = max(0, braces - 1)
        elif not quoted and char == "=" and braces == 0:
            return index
    return -1


def _bib_entry_end(text: str, opening: int) -> int:
    opener = text[opening]
    closer = "}" if opener == "{" else ")"
    depth = 1
    quoted = False
    escaped = False
    for index in range(opening + 1, len(text)):
        char = text[index]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"' and depth == 1:
            quoted = not quoted
            continue
        if quoted:
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return index
    raise CitationToolError(f"Unclosed BibTeX entry at character {opening}")


def _eval_bib_value(raw_value: str, macros: Dict[str, str]) -> Tuple[str, List[str]]:
    """Evaluate BibTeX field expression supporting # concatenation and @string macros."""
    pieces = _split_top_level(raw_value.strip(), "#")
    unresolved: List[str] = []
    evaluated: List[str] = []
    for piece in pieces:
        token = piece.strip()
        if not token:
            continue
        if (token.startswith("{") and token.endswith("}")) or (token.startswith('"') and token.endswith('"')):
            evaluated.append(token[1:-1])
        elif token.isdigit():
            evaluated.append(token)
        elif re.fullmatch(r"[A-Za-z][A-Za-z0-9_:-]*", token):
            key = token.casefold()
            if key in macros:
                evaluated.append(macros[key])
            else:
                unresolved.append(token)
                evaluated.append(token)
        else:
            evaluated.append(clean_field(token))
    return "".join(evaluated).strip(), unresolved


def parse_bibtex(text: str, path: Path) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    macros: Dict[str, str] = dict(STANDARD_BIBTEX_MONTHS)
    pattern = re.compile(r"@\s*([A-Za-z]+)\s*([({])")
    position = 0
    while True:
        match = pattern.search(text, position)
        if not match:
            break
        # Ignore @ inside a % line comment outside entries.
        line_start = text.rfind("\n", 0, match.start()) + 1
        prefix = text[line_start : match.start()]
        if "%" in prefix and not prefix.rstrip().endswith("\\%"):
            position = match.end()
            continue

        entry_type = match.group(1).lower()
        opening = match.end() - 1
        ending = _bib_entry_end(text, opening)
        body = text[opening + 1 : ending]
        position = ending + 1

        if entry_type in {"comment", "preamble"}:
            continue
        if entry_type == "string":
            eq = _top_level_equal(body)
            if eq > 0:
                m_name = body[:eq].strip().casefold()
                m_val, _ = _eval_bib_value(body[eq + 1 :], macros)
                if m_name:
                    macros[m_name] = m_val
            continue

        chunks = _split_top_level(body, ",")
        key = chunks[0].strip()
        line = text.count("\n", 0, match.start()) + 1
        if not key:
            raise CitationToolError(f"{path}: BibTeX entry without a key near line {line}")
        record = base_record(str(path), "bibtex", key, line)
        record["entry_type"] = entry_type
        fields: Dict[str, str] = {}
        unresolved_fields: List[Dict[str, object]] = []
        duplicate_fields: List[str] = []
        for chunk in chunks[1:]:
            if not chunk.strip():
                continue
            equal = _top_level_equal(chunk)
            if equal < 0:
                raise CitationToolError(f"{path}:{line}: malformed field in entry {key}")
            name = chunk[:equal].strip().lower()
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_:-]*", name):
                raise CitationToolError(f"{path}:{line}: invalid field name '{name}' in entry {key}")
            value, missing_macros = _eval_bib_value(chunk[equal + 1 :], macros)
            if name in fields:
                duplicate_fields.append(name)
            fields[name] = value
            if missing_macros:
                unresolved_fields.append({"field": name, "macros": missing_macros, "raw": chunk[equal + 1 :].strip()})
        record["fields"] = fields
        record["unresolved_fields"] = unresolved_fields
        record["duplicate_fields"] = duplicate_fields
        records.append(finalize_record(record))
    return records


# ---------- RIS parser ----------

def parse_ris(text: str, path: Path) -> List[Dict[str, object]]:
    mapping = {
        "TI": "title", "T1": "title", "DO": "doi", "PY": "year", "Y1": "year", "DA": "date",
        "JO": "journal", "JF": "journal", "JA": "journal", "T2": "journal",
        "VL": "volume", "IS": "number", "SP": "SP", "EP": "EP",
        "SN": "issn", "UR": "url", "AB": "abstract", "N2": "abstract",
        "PB": "publisher", "CY": "address", "ID": "id", "LA": "language",
        "N1": "note", "M3": "type_detail", "AN": "accession",
    }
    records: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    fields: Dict[str, str] = {}
    authors: List[str] = []
    editors: List[str] = []
    last_tag = ""

    def finish() -> None:
        nonlocal current, fields, authors, editors
        if current is None:
            return
        if "SP" in fields:
            sp = fields.pop("SP")
            ep = fields.pop("EP", "")
            fields["pages"] = f"{sp}-{ep}" if ep else sp
        if authors:
            fields["author"] = " and ".join(authors)
        if editors:
            fields["editor"] = " and ".join(editors)
        current["fields"] = fields
        records.append(finalize_record(current))
        current = None
        fields = {}
        authors = []
        editors = []

    for line_number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^([A-Z][A-Z0-9])\s{1,2}-\s?(.*)$", line)
        if not match:
            if current is not None and last_tag and line.strip():
                if last_tag in {"AU", "A1"} and authors:
                    authors[-1] += " " + line.strip()
                elif last_tag in {"ED", "A2"} and editors:
                    editors[-1] += " " + line.strip()
                else:
                    name = mapping.get(last_tag, last_tag.lower())
                    if name in fields:
                        fields[name] += " " + line.strip()
            continue
        tag, value = match.group(1), match.group(2).strip()
        last_tag = tag
        if tag == "TY":
            if current is not None:
                finish()
            current = base_record(str(path), "ris", f"ris_{line_number}", line_number)
            current["entry_type"] = value.lower()
            fields = {}
            authors = []
            editors = []
        elif tag == "ER":
            finish()
        elif current is not None:
            if tag in {"AU", "A1"}:
                if value:
                    authors.append(value)
            elif tag in {"ED", "A2"}:
                if value:
                    editors.append(value)
            elif tag == "ID" and value:
                current["key"] = value
                fields["id"] = value
            else:
                name = mapping.get(tag, tag.lower())
                if not value:
                    continue
                if name in fields and name not in {"title", "journal", "year", "doi"}:
                    fields[name] += "; " + value
                elif name not in fields:
                    fields[name] = value
    if current is not None:
        finish()
    return records


# ---------- EndNote Tagged (.enw) ----------

def parse_endnote(text: str, path: Path) -> List[Dict[str, object]]:
    mapping = {
        "T": "title", "R": "doi", "D": "year", "J": "journal", "B": "booktitle",
        "V": "volume", "N": "number", "P": "pages", "U": "url", "X": "abstract",
        "I": "publisher", "C": "address", "@": "issn", "G": "language", "F": "label", "Z": "note",
    }
    records: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    fields: Dict[str, str] = {}
    authors: List[str] = []
    editors: List[str] = []
    last_tag = ""

    def finish() -> None:
        nonlocal current, fields, authors, editors
        if current is None:
            return
        if authors:
            fields["author"] = " and ".join(authors)
        if editors:
            fields["editor"] = " and ".join(editors)
        if fields.get("label"):
            current["key"] = fields["label"]
        current["fields"] = fields
        records.append(finalize_record(current))
        current = None
        fields = {}
        authors = []
        editors = []

    for line_number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^%([0-9A-Za-z@])\s+(.*)$", line)
        if not match:
            if current is not None and last_tag and line.strip():
                name = mapping.get(last_tag, last_tag.lower())
                if name in fields:
                    fields[name] += " " + line.strip()
            continue
        tag, value = match.group(1), match.group(2).strip()
        last_tag = tag
        if tag == "0":
            finish()
            current = base_record(str(path), "endnote", f"endnote_{line_number}", line_number)
            current["entry_type"] = value.lower()
        elif current is not None:
            if tag == "A":
                authors.append(value)
            elif tag == "E":
                editors.append(value)
            else:
                name = mapping.get(tag, tag.lower())
                fields[name] = value
    finish()
    return records


# ---------- EndNote XML (.xml) ----------

def parse_endnote_xml(text: str, path: Path) -> List[Dict[str, object]]:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CitationToolError(f"{path}: malformed EndNote XML: {exc}") from exc

    def _txt(node: Optional[ET.Element]) -> str:
        if node is None:
            return ""
        return "".join(node.itertext()).strip()

    records: List[Dict[str, object]] = []
    for idx, rec_node in enumerate(root.iter("record"), 1):
        rec_num = _txt(rec_node.find("rec-number")) or f"xml_{idx}"
        record = base_record(str(path), "endnote-xml", f"enxml_{rec_num}", idx)
        ref_type = rec_node.find("ref-type")
        record["entry_type"] = (ref_type.attrib.get("name", "") if ref_type is not None else "article").lower()
        fields: Dict[str, str] = {}
        authors = [_txt(a) for a in rec_node.findall(".//contributors/authors/author") if _txt(a)]
        if authors:
            fields["author"] = " and ".join(authors)
        title = _txt(rec_node.find(".//titles/title"))
        if title:
            fields["title"] = title
        journal = _txt(rec_node.find(".//periodical/full-title")) or _txt(rec_node.find(".//titles/secondary-title"))
        if journal:
            fields["journal"] = journal
        year = _txt(rec_node.find(".//dates/year"))
        if year:
            fields["year"] = year
        for tag, target in (
            ("volume", "volume"), ("number", "number"), ("pages", "pages"),
            ("electronic-resource-num", "doi"), ("abstract", "abstract"),
            ("publisher", "publisher"), ("pub-location", "address"), ("isbn", "isbn"),
            ("language", "language"),
        ):
            val = _txt(rec_node.find(tag))
            if val:
                fields[target] = val
        url = _txt(rec_node.find(".//urls/related-urls/url"))
        if url:
            fields["url"] = url
        record["fields"] = fields
        records.append(finalize_record(record))
    return records


# ---------- CNKI RefWorks (.txt) ----------

def parse_cnki_refworks(text: str, path: Path) -> List[Dict[str, object]]:
    mapping = {
        "T1": "title", "JF": "journal", "JO": "journal", "T2": "booktitle",
        "YR": "year", "VO": "volume", "IS": "number", "OP": "pages",
        "DO": "doi", "SN": "issn", "AB": "abstract", "PB": "publisher",
        "PP": "address", "LK": "url", "LA": "language", "DS": "database",
        "AD": "affiliation", "K1": "keywords",
    }
    records: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    fields: Dict[str, str] = {}
    authors: List[str] = []

    def finish() -> None:
        nonlocal current, fields, authors
        if current is None:
            return
        if authors:
            fields["author"] = " and ".join(authors)
        current["fields"] = fields
        records.append(finalize_record(current))
        current = None
        fields = {}
        authors = []

    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            if current is not None and fields:
                finish()
            continue
        match = re.match(r"^([A-Z][A-Z0-9])\s+(.*)$", line)
        if not match:
            continue
        tag, value = match.group(1), match.group(2).strip()
        if tag == "RT":
            finish()
            current = base_record(str(path), "cnki-refworks", f"cnki_{line_number}", line_number)
            current["entry_type"] = value.lower()
        elif current is not None:
            if tag in {"A1", "AU"}:
                # CNKI often puts semicolon-separated authors on a single A1 line.
                for item in re.split(r"[;；]+", value):
                    item = item.strip()
                    if item:
                        authors.append(item)
            else:
                name = mapping.get(tag, tag.lower())
                if value:
                    fields[name] = value
    finish()
    return records


# ---------- NoteExpress (.txt / .net) ----------

def parse_noteexpress(text: str, path: Path) -> List[Dict[str, object]]:
    mapping = {
        "title": "title", "journal": "journal", "secondary title": "booktitle",
        "year": "year", "volume": "volume", "issue": "number", "pages": "pages",
        "doi": "doi", "abstract": "abstract", "publisher": "publisher",
        "place published": "address", "url": "url", "issn": "issn", "isbn": "isbn",
        "language": "language",
    }
    records: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    fields: Dict[str, str] = {}
    authors: List[str] = []

    def finish() -> None:
        nonlocal current, fields, authors
        if current is None:
            return
        if authors:
            fields["author"] = " and ".join(authors)
        current["fields"] = fields
        records.append(finalize_record(current))
        current = None
        fields = {}
        authors = []

    for line_number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^\{([^}]+)\}\s*[:：]\s*(.*)$", line.strip())
        if not match:
            continue
        tag = match.group(1).strip().casefold()
        value = match.group(2).strip()
        if tag == "reference type":
            finish()
            current = base_record(str(path), "noteexpress", f"ne_{line_number}", line_number)
            current["entry_type"] = value.lower()
        elif current is not None:
            if tag == "author":
                for item in re.split(r"[;；]+", value):
                    if item.strip():
                        authors.append(item.strip())
            elif tag in mapping and value:
                fields[mapping[tag]] = value
    finish()
    return records


# ---------- PubMed MEDLINE / NBIB (.nbib) ----------

def parse_nbib(text: str, path: Path) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    fields: Dict[str, str] = {}
    fau_authors: List[str] = []
    au_authors: List[str] = []
    last_tag = ""

    def finish() -> None:
        nonlocal current, fields, fau_authors, au_authors
        if current is None:
            return
        chosen = fau_authors or au_authors
        if chosen:
            fields["author"] = " and ".join(chosen)
        current["fields"] = fields
        records.append(finalize_record(current))
        current = None
        fields = {}
        fau_authors = []
        au_authors = []

    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        match = re.match(r"^([A-Z]{2,4})\s*-\s(.*)$", line)
        if not match:
            if current is not None and line.startswith("      ") and last_tag:
                cont = line.strip()
                if last_tag == "TI":
                    fields["title"] = (fields.get("title", "") + " " + cont).strip()
                elif last_tag == "AB":
                    fields["abstract"] = (fields.get("abstract", "") + " " + cont).strip()
                elif last_tag == "JT":
                    fields["journal"] = (fields.get("journal", "") + " " + cont).strip()
            continue
        tag, value = match.group(1).strip(), match.group(2).strip()
        last_tag = tag
        if tag == "PMID":
            finish()
            current = base_record(str(path), "nbib", f"pmid_{value}", line_number)
            current["entry_type"] = "article"
            fields["pmid"] = value
        elif current is not None:
            if tag == "FAU":
                fau_authors.append(value)
            elif tag == "AU":
                au_authors.append(value)
            elif tag == "TI":
                fields["title"] = value
            elif tag == "JT":
                fields["journal"] = value
            elif tag == "TA" and "journal" not in fields:
                fields["journal"] = value
            elif tag == "DP":
                fields["year"] = value
            elif tag == "VI":
                fields["volume"] = value
            elif tag == "IP":
                fields["number"] = value
            elif tag == "PG":
                fields["pages"] = value
            elif tag == "AB":
                fields["abstract"] = value
            elif tag == "IS":
                fields["issn"] = value.split()[0]
            elif tag == "LA":
                fields["language"] = value
            elif tag == "PMC":
                fields["pmcid"] = value
            elif tag in {"LID", "AID"} and "[doi]" in value.casefold():
                fields["doi"] = re.sub(r"\s*\[doi\]\s*$", "", value, flags=re.I)
    finish()
    return records


# ---------- CSL-JSON (.json) ----------

def parse_csl_json(text: str, path: Path) -> List[Dict[str, object]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CitationToolError(f"{path}: invalid CSL JSON: {exc}") from exc
    if isinstance(data, dict):
        if isinstance(data.get("references"), list):
            data = data["references"]
        elif isinstance(data.get("items"), list):
            data = data["items"]
        else:
            data = [data]
    if not isinstance(data, list):
        raise CitationToolError(f"{path}: CSL JSON must be an object, list, or references/items container")
    records: List[Dict[str, object]] = []
    for index, item in enumerate(data, 1):
        if not isinstance(item, dict):
            raise CitationToolError(f"{path}: CSL item {index} is not an object")
        key = str(item.get("id", f"csl_{index}"))
        record = base_record(str(path), "csl-json", key, index)
        record["entry_type"] = str(item.get("type", "article"))
        fields: Dict[str, str] = {}
        for source, target in {
            "title": "title", "DOI": "doi", "doi": "doi",
            "container-title": "journal", "volume": "volume",
            "issue": "number", "page": "pages", "URL": "url", "url": "url",
            "abstract": "abstract", "publisher": "publisher",
            "publisher-place": "address", "ISSN": "issn", "ISBN": "isbn",
            "PMID": "pmid", "language": "language",
        }.items():
            if item.get(source) is not None:
                fields[target] = str(item[source])
        issued = item.get("issued", {})
        if isinstance(issued, dict) and issued.get("date-parts"):
            parts = issued["date-parts"]
            if parts and isinstance(parts[0], list) and parts[0]:
                fields["year"] = str(parts[0][0])
        elif item.get("year") is not None:
            fields["year"] = str(item["year"])
        authors: List[str] = []
        for author in item.get("author", []):
            if isinstance(author, str):
                authors.append(author)
            elif isinstance(author, dict):
                if author.get("literal"):
                    authors.append("{" + str(author["literal"]) + "}")
                else:
                    fam = str(author.get("family", "")).strip()
                    giv = str(author.get("given", "")).strip()
                    if fam and giv:
                        authors.append(f"{fam}, {giv}")
                    elif fam or giv:
                        authors.append(fam or giv)
        if authors:
            fields["author"] = " and ".join(authors)
        record["fields"] = fields
        records.append(finalize_record(record))
    return records


# ---------- CSV / TSV bibliography tables ----------

_CSV_COL_MAP: Dict[str, str] = {
    "key": "key", "id": "key", "citekey": "key", "citation_key": "key",
    "type": "entry_type", "entry_type": "entry_type", "document type": "entry_type", "文献类型": "entry_type",
    "title": "title", "article title": "title", "题名": "title", "标题": "title",
    "author": "author", "authors": "author", "作者": "author",
    "year": "year", "pub_year": "year", "publication year": "year", "年份": "year", "年": "year",
    "journal": "journal", "source title": "journal", "venue": "journal", "container": "journal", "期刊": "journal", "来源": "journal",
    "volume": "volume", "vol": "volume", "卷": "volume",
    "issue": "number", "number": "number", "no": "number", "期": "number",
    "pages": "pages", "page": "pages", "页码": "pages",
    "doi": "doi", "url": "url", "link": "url",
    "publisher": "publisher", "出版社": "publisher", "出版者": "publisher",
    "address": "address", "place": "address", "出版地": "address",
    "abstract": "abstract", "摘要": "abstract",
    "pmid": "pmid", "isbn": "isbn", "issn": "issn", "arxiv": "arxiv", "language": "language",
}


def parse_csv_tsv(text: str, path: Path, delimiter: str = ",") -> List[Dict[str, object]]:
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return []
    records: List[Dict[str, object]] = []
    for idx, row in enumerate(reader, 2):
        fields: Dict[str, str] = {}
        key = f"row_{idx}"
        entry_type = "article"
        for col, val in row.items():
            if col is None or val is None or not val.strip():
                continue
            mapped = _CSV_COL_MAP.get(col.strip().casefold())
            if not mapped:
                continue
            if mapped == "key":
                key = val.strip()
            elif mapped == "entry_type":
                entry_type = val.strip().lower()
            else:
                fields[mapped] = val.strip()
        if not fields:
            continue
        record = base_record(str(path), "csv" if delimiter == "," else "tsv", key, idx)
        record["entry_type"] = entry_type
        record["fields"] = fields
        records.append(finalize_record(record))
    return records


# ---------- Plain-text reference entry parser (for manuscript lists & .txt libs) ----------

_REF_DOC_CODE = re.compile(r"\[(J|M|C|D|R|S|P|N|DB|CP|EB|G)(?:/[A-Z]+)?\]", flags=re.I)


def parse_reference_entry_text(
    raw_text: str,
    label: str = "",
    source_path: str = "<manuscript>",
    line: int = 1,
) -> Dict[str, object]:
    """Best-effort structured parser for a single formatted reference line (GB/T 7714, APA, IEEE, Vancouver)."""
    text = re.sub(r"\s+", " ", raw_text).strip()
    # Strip leading label [1], ［1］, 【1】, 1., (1), etc.
    body = re.sub(r"^(?:-\s+)?(?:\[\d+\]|［\d+］|【\d+】|\(\d+\)|（\d+）|\d+[.．、\)])\s*", "", text).strip()
    record = base_record(source_path, "plaintext-ref", label or f"ref_{line}", line)
    fields: Dict[str, str] = {}

    # Extract DOI, arXiv, URL
    doi = normalize_doi(body)
    if doi:
        fields["doi"] = doi
    arxiv = normalize_arxiv(body)
    if arxiv:
        fields["arxiv"] = arxiv
    url_m = re.search(r"https?://[^\s,;\]]+", body)
    if url_m:
        fields["url"] = url_m.group(0).rstrip(".,;)")

    # Detect GB/T 7714 document type code [J], [C], [M], [D], [EB/OL], etc.
    code_m = _REF_DOC_CODE.search(body)
    if code_m:
        code_letter = code_m.group(1).upper()
        record["entry_type"] = ENTRY_TYPE_NORMALIZE.get(code_letter.lower(), "article")
        before_code = body[: code_m.start()].strip()
        after_code = body[code_m.end() :].lstrip(".。/:： ").strip()
        # Split before_code into authors . title
        split_m = re.match(r"^([^.。]+)[.。]\s*(.+)$", before_code)
        if split_m:
            fields["author"] = split_m.group(1).strip()
            fields["title"] = split_m.group(2).strip()
        else:
            fields["title"] = before_code
        # Parse after_code: Journal, 2023, 53(4): 512-520.
        yr_m = re.search(r"\b((?:18|19|20|21)\d{2})\b", after_code)
        if yr_m:
            fields["year"] = yr_m.group(1)
            journal_part = after_code[: yr_m.start()].strip(" ,.，。/:")
            if journal_part:
                fields["journal"] = journal_part
            tail = after_code[yr_m.end() :]
            vip = re.search(r"[,\s]*(\d+)(?:\s*\(([^)]+)\))?\s*[:：]\s*([A-Za-z]?\d+(?:\s*[-–—]\s*[A-Za-z]?\d+)?)", tail)
            if vip:
                fields["volume"] = vip.group(1)
                if vip.group(2):
                    fields["number"] = vip.group(2).strip()
                fields["pages"] = vip.group(3)
            else:
                pg = re.search(r"[:：]\s*([A-Za-z]?\d+(?:\s*[-–—]\s*[A-Za-z]?\d+)?)", tail)
                if pg:
                    fields["pages"] = pg.group(1)
    else:
        record["entry_type"] = "article"
        # Try APA: Author (2020). Title. Journal, vol(issue), pages.
        apa_m = re.match(r"^(.+?)\s*\(((?:18|19|20|21)\d{2}[a-z]?)\)\.\s*(.+)$", body)
        # Try IEEE: Authors, "Title," Journal, vol. X, no. Y, pp. Z, 2020.
        ieee_m = re.match(r'^(.+?),\s*[“"](.+?)[”"][,.]?\s*(.*)$', body)
        if apa_m:
            fields["author"] = apa_m.group(1).strip()
            fields["year"] = apa_m.group(2)[:4]
            rest = apa_m.group(3)
            # Split title from container at first sentence period
            t_split = re.split(r"\.\s+", rest, maxsplit=1)
            fields["title"] = t_split[0].strip()
            if len(t_split) > 1:
                c_part = re.sub(r"https?://\S+", "", t_split[1]).replace("*", "").strip()
                c_m = re.match(r"^([^,]+),\s*(\d+)(?:\(([^)]+)\))?(?:,\s*([A-Za-z]?\d+(?:\s*[-–—]\s*[A-Za-z]?\d+)?))?", c_part)
                if c_m:
                    fields["journal"] = c_m.group(1).strip()
                    fields["volume"] = c_m.group(2)
                    if c_m.group(3):
                        fields["number"] = c_m.group(3)
                    if c_m.group(4):
                        fields["pages"] = c_m.group(4)
                elif c_part:
                    fields["journal"] = c_part.rstrip(".")
        elif ieee_m:
            fields["author"] = ieee_m.group(1).strip()
            fields["title"] = ieee_m.group(2).strip().rstrip(",.")
            rest = ieee_m.group(3).replace("*", "")
            yr_m = re.search(r"\b((?:18|19|20|21)\d{2})\b", rest)
            if yr_m:
                fields["year"] = yr_m.group(1)
            v_m = re.search(r"\bvol\.\s*(\d+)", rest, flags=re.I)
            if v_m:
                fields["volume"] = v_m.group(1)
            n_m = re.search(r"\bno\.\s*(\w+)", rest, flags=re.I)
            if n_m:
                fields["number"] = n_m.group(1)
            p_m = re.search(r"\bpp?\.\s*([A-Za-z]?\d+(?:\s*[-–—]\s*[A-Za-z]?\d+)?)", rest, flags=re.I)
            if p_m:
                fields["pages"] = p_m.group(1)
            j_part = rest.split(",")[0].strip()
            if j_part and not re.match(r"^(?:vol|no|pp?|doi|\d{4})", j_part, flags=re.I):
                fields["journal"] = j_part
        else:
            # Generic fallback: extract year, split first period for author/title
            yr_m = re.search(r"\b((?:18|19|20|21)\d{2})\b", body)
            if yr_m:
                fields["year"] = yr_m.group(1)
            parts = re.split(r"(?<=[.。])\s+", body, maxsplit=2)
            if len(parts) >= 2:
                fields["author"] = parts[0].rstrip(".。").strip()
                fields["title"] = parts[1].rstrip(".。").strip()
                if len(parts) >= 3:
                    fields["journal"] = parts[2].split(",")[0].split(".")[0].strip()
            else:
                fields["title"] = body

    record["fields"] = fields
    record["raw_text"] = raw_text
    return finalize_record(record)


def parse_plaintext_library(text: str, path: Path) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    entry_pat = re.compile(r"^\s*(?:-\s+)?(?:\[(\d+)\]|［(\d+)］|【(\d+)】|\((\d+)\)|（(\d+)）|(\d+)[.．、\)])\s*(.+)$")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    numbered_hits = sum(1 for ln in lines if entry_pat.match(ln))
    if numbered_hits >= 1:
        blocks: List[Tuple[int, str, str]] = []
        for idx, line in enumerate(text.splitlines(), 1):
            m = entry_pat.match(line)
            if m:
                lbl = next(g for g in m.groups()[:6] if g is not None)
                blocks.append((idx, lbl, line.strip()))
            elif blocks and line.strip():
                lno, lbl, prev = blocks[-1]
                blocks[-1] = (lno, lbl, prev + " " + line.strip())
        for lno, lbl, content in blocks:
            records.append(parse_reference_entry_text(content, label=lbl, source_path=str(path), line=lno))
    else:
        for idx, line in enumerate(text.splitlines(), 1):
            if len(line.strip()) >= 15:
                records.append(parse_reference_entry_text(line.strip(), label=f"line_{idx}", source_path=str(path), line=idx))
    return records


# ---------- Auto-detection & unified loader ----------

def detect_library_format(text: str, path: Path) -> str:
    suffix = path.suffix.lower()
    head = text[:8000]
    if suffix in {".bib", ".bibtex"}:
        return "bibtex"
    if suffix == ".ris":
        return "ris"
    if suffix in {".enw", ".endnote"}:
        return "endnote"
    if suffix in {".nbib", ".medline"}:
        return "nbib"
    if suffix == ".json":
        return "csl_json"
    if suffix == ".xml":
        if "<records" in head or "<record>" in head:
            return "endnote_xml"
    if suffix == ".csv":
        return "csv"
    if suffix == ".tsv":
        return "tsv"

    # Content sniffing for .txt, .net, or misnamed files
    if re.search(r"^\s*TY\s{1,2}-\s", head, flags=re.M):
        return "ris"
    if re.search(r"^%0\s+", head, flags=re.M):
        return "endnote"
    if re.search(r"^PMID-\s*\d+", head, flags=re.M):
        return "nbib"
    if re.search(r"^RT\s+\S+", head, flags=re.M) and re.search(r"^(?:T1|A1|JF|YR)\s+", head, flags=re.M):
        return "cnki_refworks"
    if re.search(r"^\{Reference Type\}\s*[:：]", head, flags=re.M | re.I):
        return "noteexpress"
    if re.search(r"@\s*(?:article|inproceedings|book|misc|phdthesis|techreport|incollection|online)\s*[({]", head, flags=re.I):
        return "bibtex"
    stripped = head.lstrip()
    if stripped.startswith(("[", "{")):
        return "csl_json"
    if stripped.startswith("<") and "<record" in head:
        return "endnote_xml"
    return "plaintext"


def load_library(path: Path) -> List[Dict[str, object]]:
    if not path.is_file():
        raise CitationToolError(f"Library is not a readable file: {path}")
    text = read_text(path)
    fmt = detect_library_format(text, path)
    if fmt == "bibtex":
        records = parse_bibtex(text, path)
    elif fmt == "ris":
        records = parse_ris(text, path)
    elif fmt == "endnote":
        records = parse_endnote(text, path)
    elif fmt == "endnote_xml":
        records = parse_endnote_xml(text, path)
    elif fmt == "cnki_refworks":
        records = parse_cnki_refworks(text, path)
    elif fmt == "noteexpress":
        records = parse_noteexpress(text, path)
    elif fmt == "nbib":
        records = parse_nbib(text, path)
    elif fmt == "csl_json":
        records = parse_csl_json(text, path)
    elif fmt == "csv":
        records = parse_csv_tsv(text, path, delimiter=",")
    elif fmt == "tsv":
        records = parse_csv_tsv(text, path, delimiter="\t")
    elif fmt == "plaintext":
        records = parse_plaintext_library(text, path)
    else:
        raise CitationToolError(f"Unsupported library format: {path}")
    if not records:
        raise CitationToolError(f"No reference records parsed from {path} (detected format: {fmt})")
    return records


def load_libraries(paths: Sequence[Path]) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    for path in paths:
        for record in load_library(path):
            record["record_id"] = f"r{len(records) + 1:04d}"
            records.append(record)
    return records
