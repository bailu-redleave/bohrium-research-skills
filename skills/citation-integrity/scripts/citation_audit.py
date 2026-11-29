#!/usr/bin/env python3
"""Deterministic citation inventory, duplicate, and numeric-label auditing.

Runtime dependency: Python 3.9+ standard library only.
The tool reports evidence and candidates; it does not decide whether a source
supports a scientific claim. All renumbering writes a new manuscript file.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET


class CitationToolError(ValueError):
    """An input or validation error that should produce a nonzero exit."""


def strict_json(text: str) -> object:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise CitationToolError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def nonfinite(value):
        raise CitationToolError(f"Non-finite JSON number: {value}")

    import math
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            nonfinite(value)
        return number
    return json.loads(text, object_pairs_hook=pairs, parse_constant=nonfinite, parse_float=finite_float)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CitationToolError(f"{path}: expected UTF-8 text: {exc}") from exc
    except OSError as exc:
        raise CitationToolError(f"{path}: cannot read: {exc}") from exc


def write_json(path: Path, value: object, force: bool = False) -> None:
    if path.exists() and not force:
        raise CitationToolError(f"Refusing to overwrite existing output: {path}; use --force")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8"
        )
        tmp.replace(path)
    except OSError as exc:
        raise CitationToolError(f"{path}: cannot write: {exc}") from exc


def split_top_level(text: str, delimiter: str = ",") -> List[str]:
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
        elif (
            char == delimiter
            and braces == 0
            and brackets == 0
            and parentheses == 0
        ):
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


def top_level_equal(text: str) -> int:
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


def bib_entry_end(text: str, opening: int) -> int:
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
        if char == '"':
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


def clean_field(value: str) -> str:
    value = value.strip().rstrip(",").strip()
    if len(value) >= 2 and (
        (value[0] == "{" and value[-1] == "}")
        or (value[0] == '"' and value[-1] == '"')
    ):
        value = value[1:-1].strip()
    return value


def normalize_doi(value: str) -> str:
    value = clean_field(value).strip()
    match = re.search(r"10\.\d{4,9}/[^\s<>\"']+", value, flags=re.I)
    if not match:
        return ""
    doi = match.group(0).rstrip(".,;，。；")
    while doi.endswith(("}", "]", ")")) and doi.count(doi[-1]) > doi.count(
        {"}": "{", "]": "[", ")": "("}[doi[-1]]
    ):
        doi = doi[:-1]
    return doi.casefold()


def plain_title(value: str) -> str:
    value = clean_field(value)
    value = re.sub(r"\\(?:[a-zA-Z]+|.)", " ", value)
    value = value.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", value).strip()


def normalize_title(value: str) -> str:
    value = unicodedata.normalize("NFKC", plain_title(value)).casefold()
    return "".join(char for char in value if char.isalnum())


def extract_year(value: str) -> str:
    match = re.search(r"(?:18|19|20|21)\d{2}", clean_field(value))
    return match.group(0) if match else ""


def first_author(value: str) -> str:
    value = clean_field(value)
    authors = re.split(r"\s+and\s+", value, maxsplit=1, flags=re.I)
    first = authors[0].strip().strip("{}").strip()
    if not first:
        return ""
    if "," in first:
        surname = first.split(",", 1)[0]
    else:
        tokens = first.split()
        surname = tokens[-1] if len(tokens) > 1 and re.search(r"[A-Za-z]", first) else first
    surname = unicodedata.normalize("NFKC", surname).casefold()
    return "".join(char for char in surname if char.isalnum())


def base_record(source_path: Path, source_format: str, key: str, line: int) -> Dict[str, object]:
    return {
        "record_id": "",
        "source_path": str(source_path),
        "source_format": source_format,
        "source_line": line,
        "key": key,
        "entry_type": "",
        "fields": {},
    }


def finalize_record(record: Dict[str, object]) -> Dict[str, object]:
    fields = record["fields"]
    assert isinstance(fields, dict)
    record["title"] = plain_title(str(fields.get("title", "")))
    record["title_normalized"] = normalize_title(str(fields.get("title", "")))
    record["doi"] = normalize_doi(str(fields.get("doi", "")))
    record["year"] = extract_year(str(fields.get("year", "")))
    record["first_author"] = first_author(str(fields.get("author", "")))
    record["container"] = plain_title(
        str(fields.get("journal", fields.get("booktitle", fields.get("container-title", ""))))
    )
    return record


def parse_bibtex(text: str, path: Path) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    pattern = re.compile(r"@\s*([A-Za-z]+)\s*([({])")
    position = 0
    while True:
        match = pattern.search(text, position)
        if not match:
            break
        entry_type = match.group(1).lower()
        opening = match.end() - 1
        ending = bib_entry_end(text, opening)
        body = text[opening + 1 : ending]
        position = ending + 1
        if entry_type in {"comment", "preamble", "string"}:
            continue
        chunks = split_top_level(body)
        key = chunks[0].strip()
        if not key:
            raise CitationToolError(f"{path}: BibTeX entry without a key near line {text.count(chr(10), 0, match.start()) + 1}")
        line = text.count("\n", 0, match.start()) + 1
        record = base_record(path, "bibtex", key, line)
        record["entry_type"] = entry_type
        fields: Dict[str, str] = {}
        for chunk in chunks[1:]:
            equal = top_level_equal(chunk)
            if equal < 0:
                if chunk.strip():
                    raise CitationToolError(f"{path}:{line}: malformed field in entry {key}")
                continue
            name = chunk[:equal].strip().lower()
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_:-]*", name):
                raise CitationToolError(f"{path}:{line}: invalid field name in entry {key}")
            fields[name] = clean_field(chunk[equal + 1 :])
        record["fields"] = fields
        records.append(finalize_record(record))
    return records


def parse_ris(text: str, path: Path) -> List[Dict[str, object]]:
    mapping = {
        "TI": "title", "T1": "title", "DO": "doi", "PY": "year", "Y1": "year",
        "JO": "journal", "JF": "journal", "T2": "journal", "VL": "volume",
        "IS": "number", "SP": "pages", "SN": "issn", "UR": "url", "AB": "abstract",
        "ID": "id",
    }
    records: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    fields: Dict[str, str] = {}
    authors: List[str] = []
    last_tag = ""
    start_line = 0

    def finish() -> None:
        nonlocal current, fields, authors
        if current is None:
            return
        if "SP" in fields:
            fields["pages"] = fields["SP"] + ("-" + fields["EP"] if fields.get("EP") else "")
        if authors:
            fields["author"] = " and ".join(authors)
        current["fields"] = fields
        records.append(finalize_record(current))
        current = None
        fields = {}
        authors = []

    for line_number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^([A-Z][A-Z0-9])\s{2}-\s?(.*)$", line)
        if not match:
            if current is not None and last_tag and line.strip():
                target = authors if last_tag in {"AU", "A1"} and authors else None
                if target is not None:
                    target[-1] += " " + line.strip()
                elif last_tag:
                    name = mapping.get(last_tag, last_tag.lower())
                    if last_tag == "SP":
                        name = "SP"
                    elif last_tag == "EP":
                        name = "EP"
                    if name in fields:
                        fields[name] += " " + line.strip()
            continue
        tag, value = match.group(1), match.group(2).strip()
        last_tag = tag
        if tag == "TY":
            if current is not None:
                finish()
            start_line = line_number
            current = base_record(path, "ris", f"ris_{line_number}", line_number)
            current["entry_type"] = value.lower()
            fields = {}
            authors = []
        elif tag == "ER":
            finish()
        elif current is not None:
            if tag in {"AU", "A1"}:
                authors.append(value)
            elif tag == "EP":
                fields["EP"] = value
            else:
                name = mapping.get(tag, tag.lower())
                if name == "pages" and tag == "SP":
                    fields["SP"] = value
                elif name in fields and value:
                    fields[name] += "; " + value
                else:
                    fields[name] = value
                if tag == "ID" and value:
                    current["key"] = value
    if current is not None:
        finish()
    return records


def parse_endnote(text: str, path: Path) -> List[Dict[str, object]]:
    mapping = {
        "T": "title", "R": "doi", "D": "year", "J": "journal", "B": "journal",
        "V": "volume", "N": "number", "P": "pages", "U": "url", "X": "abstract",
    }
    records: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    fields: Dict[str, str] = {}
    authors: List[str] = []

    def finish(line_number: int) -> None:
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
        match = re.match(r"^%([0-9A-Z@])\s?(.*)$", line)
        if not match:
            continue
        tag, value = match.group(1), match.group(2).strip()
        if tag == "0":
            finish(line_number)
            current = base_record(path, "endnote", f"endnote_{line_number}", line_number)
            current["entry_type"] = value.lower()
        elif current is not None:
            if tag == "A":
                authors.append(value)
            else:
                fields[mapping.get(tag, tag.lower())] = value
    finish(len(text.splitlines()) + 1)
    return records


def parse_csl_json(text: str, path: Path) -> List[Dict[str, object]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CitationToolError(f"{path}: invalid CSL JSON: {exc}") from exc
    if isinstance(data, dict) and isinstance(data.get("references"), list):
        data = data["references"]
    elif isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise CitationToolError(f"{path}: CSL JSON must be an item, list, or references object")
    records: List[Dict[str, object]] = []
    for index, item in enumerate(data, 1):
        if not isinstance(item, dict):
            raise CitationToolError(f"{path}: CSL item {index} is not an object")
        key = str(item.get("id", f"csl_{index}"))
        record = base_record(path, "csl-json", key, index)
        record["entry_type"] = str(item.get("type", ""))
        fields: Dict[str, object] = {}
        for source, target in {
            "title": "title", "DOI": "doi", "container-title": "container-title",
            "volume": "volume", "issue": "number", "page": "pages", "URL": "url",
            "abstract": "abstract",
        }.items():
            if item.get(source) is not None:
                fields[target] = str(item[source])
        issued = item.get("issued", {})
        if isinstance(issued, dict) and issued.get("date-parts"):
            parts = issued["date-parts"]
            if parts and parts[0]:
                fields["year"] = str(parts[0][0])
        authors = []
        first_family = ""
        for author_index, author in enumerate(item.get("author", [])):
            if not isinstance(author, dict):
                continue
            name = author.get("literal") or " ".join(
                str(author.get(part, "")).strip() for part in ("given", "family")
            ).strip()
            if name:
                authors.append(str(name))
            if author_index == 0:
                first_family = str(author.get("family", author.get("literal", "")))
        if authors:
            fields["author"] = " and ".join(authors)
        record["fields"] = fields
        finalize_record(record)
        if first_family:
            record["first_author"] = first_author(first_family)
        records.append(record)
    return records


def load_library(path: Path) -> List[Dict[str, object]]:
    if not path.is_file():
        raise CitationToolError(f"Library is not a readable file: {path}")
    suffix = path.suffix.lower()
    text = read_text(path)
    if suffix in {".bib", ".bibtex"}:
        records = parse_bibtex(text, path)
    elif suffix == ".ris":
        records = parse_ris(text, path)
    elif suffix in {".enw", ".endnote"}:
        records = parse_endnote(text, path)
    elif suffix == ".json":
        records = parse_csl_json(text, path)
    else:
        raise CitationToolError(f"Unsupported library extension: {path.suffix}; use .bib, .ris, .enw, or .json")
    if not records:
        raise CitationToolError(f"No reference records parsed from {path}")
    return records


def load_libraries(paths: Sequence[Path]) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    for path in paths:
        for record in load_library(path):
            record["record_id"] = f"r{len(records) + 1:04d}"
            records.append(record)
    return records


def title_similarity(left: Dict[str, object], right: Dict[str, object]) -> float:
    a, b = str(left["title_normalized"]), str(right["title_normalized"])
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def record_conflicts(left: Dict[str, object], right: Dict[str, object]) -> Dict[str, List[object]]:
    conflicts: Dict[str, List[object]] = {}
    for field in ("title", "doi", "year", "first_author", "container"):
        a, b = left.get(field, ""), right.get(field, "")
        if a and b and a != b:
            if field == "title" and title_similarity(left, right) >= 0.90:
                continue
            conflicts[field] = [a, b]
    return conflicts


def duplicate_analysis(records: Sequence[Dict[str, object]]) -> Dict[str, object]:
    parent = {str(record["record_id"]): str(record["record_id"]) for record in records}

    def find(item: str) -> str:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left: str, right: str) -> None:
        a, b = find(left), find(right)
        if a != b:
            root, other = min(a, b), max(a, b)
            parent[other] = root

    automatic_pairs: List[Dict[str, object]] = []
    review: List[Dict[str, object]] = []
    for left_index, left in enumerate(records):
        for right in records[left_index + 1 :]:
            a = str(left["record_id"])
            b = str(right["record_id"])
            same_doi = bool(left["doi"] and left["doi"] == right["doi"])
            same_title = bool(left["title_normalized"] and left["title_normalized"] == right["title_normalized"])
            same_year = bool(left["year"] and left["year"] == right["year"])
            same_author = bool(left["first_author"] and left["first_author"] == right["first_author"])
            similarity = title_similarity(left, right) if (same_doi or same_title or same_year or same_author) else 0.0
            rule = ""
            review_reason = ""
            conflicts = record_conflicts(left, right)
            if same_doi:
                if left["title_normalized"] and right["title_normalized"] and similarity < 0.75:
                    review_reason = "exact_doi_but_title_conflict"
                elif conflicts:
                    review_reason = "exact_doi_but_metadata_conflict"
                else:
                    rule = "exact_doi_title_consistent"
            elif same_title and same_year and same_author:
                if conflicts:
                    review_reason = "exact_title_identity_but_metadata_conflict"
                else:
                    rule = "exact_title_year_first_author"
            elif same_title:
                review_reason = "exact_title_but_year_or_author_missing_or_different"
            elif similarity >= 0.93 and (same_year or same_author):
                review_reason = "similar_title_requires_identity_review"
            if rule:
                union(a, b)
                automatic_pairs.append({
                    "record_ids": [a, b], "rule": rule,
                    "title_similarity": round(similarity, 6),
                    "conflicts": conflicts,
                })
            elif review_reason:
                review.append({
                    "record_ids": [a, b], "decision": "needs_review",
                    "reason": review_reason, "title_similarity": round(similarity, 6),
                    "titles": [left["title"], right["title"]],
                    "dois": [left["doi"], right["doi"]],
                    "years": [left["year"], right["year"]],
                    "first_authors": [left["first_author"], right["first_author"]],
                    "conflicts": conflicts,
                })
    groups: Dict[str, List[str]] = {}
    for record in records:
        record_id = str(record["record_id"])
        groups.setdefault(find(record_id), []).append(record_id)
    clusters: List[Dict[str, object]] = []
    review_clusters: List[Dict[str, object]] = []
    for members in groups.values():
        if len(members) <= 1:
            continue
        members = sorted(members)
        member_set = set(members)
        internal_review = [
            candidate for candidate in review
            if set(candidate["record_ids"]).issubset(member_set)
        ]
        work_id = f"work-{min(members)}"
        if internal_review:
            review_clusters.append({
                "work_id": work_id, "member_record_ids": members,
                "decision": "needs_review",
                "reason": "cluster_contains_internal_conflict_or_unverified_pair",
                "internal_review_pairs": internal_review,
            })
        else:
            clusters.append({
                "work_id": work_id, "member_record_ids": members,
                "decision": "merge_candidates_verified_by_rule",
            })
    clusters.sort(key=lambda item: item["work_id"])
    review_clusters.sort(key=lambda item: item["work_id"])
    review.sort(key=lambda item: item["record_ids"])
    return {
        "automatic_pairs": automatic_pairs,
        "automatic_clusters": clusters,
        "review_clusters": review_clusters,
        "review_candidates": review,
        "note": "Automatic clusters contain no known internal conflicts. Any internal review pair makes the entire connected cluster needs_review.",
    }


NUMERIC_GROUP = r"\s*(\d+(?:\s*(?:,|，|;|；|-|–|—)\s*\d+)*)\s*"
NUMERIC_CITATION = re.compile(
    r"(?<![\\\[［])(?:\[" + NUMERIC_GROUP + r"\]|［" + NUMERIC_GROUP + r"］)(?!\(|\[[^\d\]])"
)
CITE_ARGUMENT = r"(?:[ \t]*\[[^\]]*\])*[ \t]*\{[^{}]+\}"
CITE_KEY = re.compile(
    r"\[\[cite:(?P<marker>[A-Za-z0-9_.:-]+)\]\]|"
    r"\\(?:cites|(?:paren|text|auto|foot|super|smart|full)cites)\*?(?P<multi>(?:" + CITE_ARGUMENT + r")+)|"
    r"\\(?:cite[A-Za-z]*|(?:paren|text|auto|foot|super|smart|full)cite)\*?(?P<single>" + CITE_ARGUMENT + r")",
    re.IGNORECASE
)
CITE_ARGUMENT_KEYS = re.compile(r"(?:[ \t]*\[[^\]]*\])*[ \t]*\{([^{}]+)\}")
TEX_COMMENT = re.compile(r"(?<!\\)(?:\\\\)*%")
PANDOC_GROUP = re.compile(r"(?<![\\\[])\[((?:[^\[\]\n]*?)(?<![\w@])@[\w][^\[\]\n]*)\](?!\()")
PANDOC_KEY = re.compile(r"(?<![\w@])@([\w][\w:.#$/%&+?<>~\-]*)")
REFERENCE_HEADINGS = {"references", "reference", "bibliography", "reference list", "参考文献", "引用文献"}
REFERENCE_ENTRY = re.compile(r"^(\s*)(?:\[(\d+)\]|［(\d+)］|(\d+)[.．、\)])(\s*)(.*)$")


def docx_visible_text(path: Path) -> Tuple[str, List[str]]:
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        raise CitationToolError(f"{path}: cannot read DOCX visible text: {exc}") from exc
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise CitationToolError(f"{path}: malformed DOCX document.xml: {exc}") from exc
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs: List[str] = []
    locators: List[str] = []
    for index, paragraph in enumerate(root.iter(namespace + "p"), 1):
        pieces = [node.text or "" for node in paragraph.iter(namespace + "t")]
        paragraphs.append("".join(pieces))
        locators.append(f"{path}:document.xml paragraph {index}")
    return "\n".join(paragraphs), locators


def manuscript_text(path: Path) -> Tuple[str, List[str], str]:
    if not path.is_file():
        raise CitationToolError(f"Manuscript is not a readable file: {path}")
    if path.suffix.lower() == ".docx":
        text, locators = docx_visible_text(path)
        return text, locators, "docx-visible-text"
    if path.suffix.lower() not in {".md", ".markdown", ".txt", ".tex", ".ltx", ".html", ".htm"}:
        raise CitationToolError("Unsupported manuscript format; use Markdown/TXT/TeX/HTML, or DOCX for visible-text audit")
    text = read_text(path)
    locators = [f"{path}:line {index}" for index in range(1, len(text.splitlines()) + 1)]
    return text, locators, "plain-text"


def heading_info(line: str) -> Optional[Tuple[int, str]]:
    match = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
    if match:
        return len(match.group(1)), match.group(2).strip()
    stripped = re.sub(r"<[^>]+>", "", line).strip().strip("*_").strip().rstrip("：:")
    if stripped.casefold() in REFERENCE_HEADINGS:
        return 1, stripped
    return None


def is_reference_heading(title: str) -> bool:
    cleaned = re.sub(r"[*_`<>\[\]]", "", title).strip().rstrip("：:").casefold()
    return cleaned in REFERENCE_HEADINGS


def reference_section(lines: Sequence[str]) -> Optional[Dict[str, object]]:
    start = None
    level = 1
    for index, line in enumerate(lines):
        info = heading_info(line)
        if info and is_reference_heading(info[1]):
            start, level = index, info[0]
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start + 1, len(lines)):
        info = heading_info(lines[index])
        if info and info[0] <= level and not REFERENCE_ENTRY.match(lines[index]):
            end = index
            break
    entries: List[Dict[str, object]] = []
    starts: List[Tuple[int, re.Match[str]]] = []
    for index in range(start + 1, end):
        match = REFERENCE_ENTRY.match(lines[index])
        if match:
            starts.append((index, match))
    for entry_index, (line_index, match) in enumerate(starts):
        block_end = starts[entry_index + 1][0] if entry_index + 1 < len(starts) else end
        label = next(group for group in match.group(2, 3, 4) if group is not None)
        entries.append({
            "label": label, "line_index": line_index, "block_start": line_index,
            "block_end": block_end, "text": "\n".join(lines[line_index:block_end]),
        })
    return {"start": start, "end": end, "level": level, "entries": entries}


def expand_numeric_group(group: str) -> List[str]:
    normalized = re.sub(r"[，；]", lambda match: "," if match.group(0) == "，" else ";", group)
    values: List[str] = []
    for part in re.split(r"[,;]", normalized):
        part = part.strip()
        range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", part)
        if range_match:
            start, end = int(range_match.group(1)), int(range_match.group(2))
            if end < start or end - start > 1000:
                raise CitationToolError(f"Invalid or excessive citation range: {part}")
            values.extend(str(value) for value in range(start, end + 1))
        elif part.isdigit():
            values.append(str(int(part)))
        elif part:
            raise CitationToolError(f"Cannot parse numeric citation: {group}")
    return list(dict.fromkeys(values))


def inline_without_code(line: str) -> str:
    return re.sub(r"`[^`]*`", lambda match: " " * len(match.group(0)), line)


def numeric_citations(lines: Sequence[str], locators: Sequence[str], excluded: Optional[Tuple[int, int]] = None) -> List[Dict[str, object]]:
    citations: List[Dict[str, object]] = []
    fenced = False
    fence_marker = ""
    for index, line in enumerate(lines):
        fence = re.match(r"^\s*(```|~~~)", line)
        if fence:
            marker = fence.group(1)
            if not fenced:
                fenced, fence_marker = True, marker
            elif marker == fence_marker:
                fenced = False
            continue
        if fenced or (excluded and excluded[0] <= index < excluded[1]):
            continue
        searchable = inline_without_code(line)
        for match in NUMERIC_CITATION.finditer(searchable):
            citations.append({
                "locator": locators[index] if index < len(locators) else f"line {index + 1}",
                "line_index": index, "raw": match.group(0),
                "labels": expand_numeric_group(match.group(1) or match.group(2)),
            })
    return citations


def citation_keys(lines: Sequence[str], locators: Sequence[str], excluded: Optional[Tuple[int, int]] = None) -> List[Dict[str, object]]:
    found: List[Dict[str, object]] = []
    fenced = False
    fence_marker = ""
    for index, line in enumerate(lines):
        fence = re.match(r"^\s*(```|~~~)", line)
        if fence:
            marker = fence.group(1)
            if not fenced:
                fenced, fence_marker = True, marker
            elif marker == fence_marker:
                fenced = False
            continue
        if fenced or (excluded and excluded[0] <= index < excluded[1]):
            continue
        searchable = inline_without_code(line)
        matches = []
        for match in CITE_KEY.finditer(searchable):
            groups = ([match["marker"]] if match["marker"] else
                      CITE_ARGUMENT_KEYS.findall(match["multi"] or match["single"]))
            matches.append((match, [key.strip() for group in groups for key in group.split(",") if key.strip()]))
        for match in PANDOC_GROUP.finditer(searchable):
            matches.append((match, PANDOC_KEY.findall(match.group(1))))
        for match, keys in sorted(matches, key=lambda pair: pair[0].start()):
            found.append({
                "locator": locators[index] if index < len(locators) else f"line {index + 1}",
                "line_index": index, "raw": match.group(0), "keys": keys,
            })
    return found


def audit_manuscript(path: Path, records: Sequence[Dict[str, object]]) -> Dict[str, object]:
    text, locators, mode = manuscript_text(path)
    lines = text.splitlines()
    if path.suffix.lower() in {".tex", ".ltx"}:
        lines = [TEX_COMMENT.split(line, maxsplit=1)[0] for line in lines]
    section = reference_section(lines)
    excluded = (int(section["start"]), int(section["end"])) if section else None
    # A numeric postnote such as [4] inside a cite command denotes a page, not a second citation.
    prose_lines = [CITE_KEY.sub(lambda m: " " * len(m.group()), line) for line in lines]
    numeric = numeric_citations(prose_lines, locators, excluded)
    keyed = citation_keys(lines, locators, excluded)
    entries = list(section["entries"]) if section else []
    cited_labels = list(dict.fromkeys(label for citation in numeric for label in citation["labels"]))
    reference_labels = [str(entry["label"]) for entry in entries]
    reference_set = set(reference_labels)
    cited_set = set(cited_labels)
    issues: List[Dict[str, object]] = []

    def issue(code: str, severity: str, message: str, **extra: object) -> None:
        issues.append({"code": code, "severity": severity, "message": message, **extra})

    if numeric and not section:
        issue("reference_section_not_found", "error", "Numeric citations exist but no reference section was detected")
    dangling = sorted(cited_set - reference_set, key=int) if section else []
    if dangling:
        issue("dangling_numeric_citations", "error", "Cited numbers missing from the reference list", labels=dangling)
    uncited = sorted(reference_set - cited_set, key=int)
    if uncited:
        issue("uncited_reference_entries", "warning", "Reference entries not cited in visible manuscript text", labels=uncited)
    duplicates = sorted({label for label in reference_labels if reference_labels.count(label) > 1}, key=int)
    if duplicates:
        issue("duplicate_reference_numbers", "error", "Reference numbers occur more than once", labels=duplicates)
    expected = [str(value) for value in range(1, len(reference_labels) + 1)]
    if reference_labels and reference_labels != expected:
        issue("reference_numbers_not_continuous", "warning", "Reference-list labels are not continuous in displayed order", observed=reference_labels, expected=expected)
    if cited_labels and cited_labels != [str(value) for value in range(1, len(cited_labels) + 1)]:
        issue("not_first_appearance_order", "warning", "First-appearance citation order differs from 1..N", observed=cited_labels)
    keys = [key for item in keyed for key in item["keys"]]
    library_keys = [str(record["key"]) for record in records]
    missing_keys = sorted(set(keys) - set(library_keys))
    if missing_keys:
        issue("missing_bibliography_keys", "error", "Citation keys missing from supplied libraries", keys=missing_keys)
    duplicate_keys = sorted({key for key in library_keys if library_keys.count(key) > 1})
    if duplicate_keys:
        issue("duplicate_bibliography_keys", "error", "Bibliography keys occur more than once; record_id remains unambiguous", keys=duplicate_keys)
    return {
        "manuscript": str(path), "read_mode": mode,
        "summary": {
            "numeric_citation_instances": len(numeric),
            "keyed_citation_instances": len(keyed),
            "unique_numeric_labels_cited": len(cited_set),
            "reference_entries": len(entries),
            "library_records": len(records),
            "issue_count": len(issues),
        },
        "numeric_citations": numeric, "keyed_citations": keyed,
        "first_appearance_numeric_labels": cited_labels,
        "reference_entries": [
            {key: value for key, value in entry.items() if not key.endswith("_index") and not key.startswith("block_")}
            for entry in entries
        ],
        "issues": issues,
        "limitations": [
            "DOCX audit covers visible document.xml text only; fields, footnotes, endnotes, comments, and rendered layout require Office-aware inspection.",
            "Author-year claim support and source identity are not inferred from citation syntax.",
        ],
    }


def compress_numbers(values: Sequence[int]) -> str:
    values = list(dict.fromkeys(values))
    pieces: List[str] = []
    index = 0
    while index < len(values):
        end = index
        while end + 1 < len(values) and values[end + 1] == values[end] + 1:
            end += 1
        length = end - index + 1
        if length >= 3:
            pieces.append(f"{values[index]}-{values[end]}")
        else:
            pieces.extend(str(values[end - offset]) for offset in range(length - 1, -1, -1))
        index = end + 1
    return ",".join(pieces)


def renumber_manuscript(source: Path, output: Path, uncited: str,
                       approved_merges: Optional[Dict[str, str]] = None) -> Dict[str, object]:
    if source.suffix.lower() == ".docx":
        raise CitationToolError("Renumbering DOCX is intentionally unsupported; use an Office-aware editor")
    if source.resolve() == output.resolve():
        raise CitationToolError("Refusing in-place manuscript overwrite; choose a new --output path")
    if output.exists():
        raise CitationToolError(f"Refusing to overwrite existing manuscript: {output}")
    text = read_text(source)
    trailing_newline = "\n" if text.endswith("\n") else ""
    lines = text.splitlines()
    locators = [f"{source}:line {index}" for index in range(1, len(lines) + 1)]
    section = reference_section(lines)
    if not section:
        raise CitationToolError("No reference section found; cannot synchronize citations and reference list")
    excluded = (int(section["start"]), int(section["end"]))
    # Use the same visible prose and command boundaries for planning and applying edits.
    visible = ([TEX_COMMENT.split(line, maxsplit=1)[0] for line in lines]
               if source.suffix.lower() in {".tex", ".ltx"} else lines)
    prose_lines = [CITE_KEY.sub(lambda m: " " * len(m.group()), line) for line in visible]
    citations = numeric_citations(prose_lines, locators, excluded)
    entries = list(section["entries"])
    if not citations or not entries:
        raise CitationToolError("Both numeric citations and numeric reference entries are required")
    reference_labels = [str(entry["label"]) for entry in entries]
    if len(set(reference_labels)) != len(reference_labels):
        raise CitationToolError("Duplicate reference-list numbers must be resolved before renumbering")
    approved_merges = dict(approved_merges or {})
    for duplicate, keeper in approved_merges.items():
        if duplicate not in reference_labels or keeper not in reference_labels:
            raise CitationToolError("A merge label does not exist in the reference list")
        if keeper in approved_merges:
            raise CitationToolError("Merge targets must be final retained labels, with no chains or self-merges")
    cited_order = list(dict.fromkeys(label for citation in citations for label in citation["labels"]))
    dangling = sorted(set(cited_order) - set(reference_labels), key=int)
    if dangling:
        raise CitationToolError(f"Dangling numeric citations: {', '.join(dangling)}")
    canonical_order = list(dict.fromkeys(approved_merges.get(label, label) for label in cited_order))
    uncited_labels = [label for label in reference_labels
                     if label not in canonical_order and label not in approved_merges]
    if uncited_labels and uncited == "error":
        raise CitationToolError(
            "Uncited reference entries: " + ", ".join(uncited_labels) + "; resolve them or explicitly choose --uncited keep/drop"
        )
    order = list(canonical_order)
    if uncited == "keep":
        order.extend(uncited_labels)
    mapping = {old: str(index) for index, old in enumerate(order, 1)}
    for duplicate, keeper in approved_merges.items():
        if keeper in mapping:
            mapping[duplicate] = mapping[keeper]

    def replace_citation(match: re.Match[str]) -> str:
        labels = expand_numeric_group(match.group(1) or match.group(2))
        mapped = sorted({int(mapping[label]) for label in labels})
        left, right = (("［", "］") if match.group(2) else ("[", "]"))
        return left + compress_numbers(mapped) + right

    new_lines: List[str] = []
    fenced = False
    fence_marker = ""
    for index, line in enumerate(lines):
        if excluded[0] <= index < excluded[1]:
            continue
        fence = re.match(r"^\s*(```|~~~)", line)
        if fence:
            marker = fence.group(1)
            if not fenced:
                fenced, fence_marker = True, marker
            elif marker == fence_marker:
                fenced = False
            new_lines.append(line)
            continue
        if not fenced:
            protected = inline_without_code(prose_lines[index])
            pieces: List[str] = []
            last = 0
            for match in NUMERIC_CITATION.finditer(protected):
                pieces.append(line[last:match.start()])
                pieces.append(replace_citation(match))
                last = match.end()
            pieces.append(line[last:])
            line = "".join(pieces)
        new_lines.append(line)

    entry_by_label = {str(entry["label"]): entry for entry in entries}
    prefix = lines[int(section["start"]):int(entries[0]["block_start"])]
    rebuilt = list(prefix)
    for old_label in order:
        entry = entry_by_label[old_label]
        block = lines[int(entry["block_start"]):int(entry["block_end"])]
        first = block[0]
        match = REFERENCE_ENTRY.match(first)
        assert match is not None
        left, right = (("［", "］") if match.group(3) else ("[", "]"))
        first = match.group(1) + left + mapping[old_label] + right + match.group(5) + match.group(6)
        rebuilt.extend([first] + block[1:])
    rebuilt.extend(lines[int(entries[-1]["block_end"]):int(section["end"])])
    insertion = excluded[0]
    final_lines = new_lines[:insertion] + rebuilt + new_lines[insertion:]
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("\n".join(final_lines) + trailing_newline, encoding="utf-8")
    except OSError as exc:
        raise CitationToolError(f"{output}: cannot write manuscript: {exc}") from exc
    return {
        "source": str(source), "output": str(output), "uncited_action": uncited,
        "mapping": [
            {"old_label": old, "new_label": mapping[old],
             "reference": str(entry_by_label[old]["text"]).splitlines()[0]}
            for old in [*order, *(label for label in approved_merges if label in mapping)]
        ],
        "dropped_uncited_labels": uncited_labels if uncited == "drop" else [],
        "approved_merges": approved_merges,
        "note": "Old labels were mapped simultaneously; reference blocks were reordered using the same mapping.",
    }


def command_audit(args: argparse.Namespace) -> None:
    records = load_libraries(args.library)
    report = audit_manuscript(args.manuscript, records)
    report["duplicates"] = duplicate_analysis(records)
    report["records"] = records
    write_json(args.output, report, args.force)
    print(json.dumps({"output": str(args.output), "summary": report["summary"]}, ensure_ascii=False))


def command_renumber(args: argparse.Namespace) -> None:
    if args.mapping.exists() and not args.force:
        raise CitationToolError(f"Refusing to overwrite existing mapping: {args.mapping}; use --force")
    merges = {}
    for pair in args.merge_label:
        match = re.fullmatch(r"([0-9]+)=([0-9]+)", pair)
        if not match:
            raise CitationToolError("--merge-label expects duplicate=retained numeric labels")
        duplicate, keeper = (str(int(label)) for label in match.groups())
        if duplicate in merges:
            raise CitationToolError("Each duplicate label may be specified at most once")
        merges[duplicate] = keeper
    result = renumber_manuscript(args.manuscript, args.output, args.uncited, merges)
    try:
        write_json(args.mapping, result, args.force)
    except Exception:
        if args.output.exists():
            args.output.unlink()
        raise
    print(json.dumps({"manuscript": str(args.output), "mapping": str(args.mapping), "mapped": len(result["mapping"])}, ensure_ascii=False))


def command_snapshot(args: argparse.Namespace) -> None:
    items = []
    for path in args.inputs:
        if not path.is_file():
            raise CitationToolError(f"Input is not a readable file: {path}")
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        items.append({"path": str(path), "bytes": path.stat().st_size, "sha256": digest.hexdigest(), "suffix": path.suffix.lower()})
    result = {"inputs": items, "hash_algorithm": "sha256"}
    write_json(args.output, result, args.force)
    print(json.dumps({"output": str(args.output), "files": len(items)}, ensure_ascii=False))


CONTRACT_METADATA = {"title", "description", "version", "type", "additionalProperties"}
JSON_SCHEMA_TYPES = {"null", "boolean", "object", "array", "number", "integer", "string"}


def contract_list_names(items: Sequence[object]) -> List[str]:
    names: List[str] = []
    for item in items:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            name = item.get("name", item.get("key", item.get("field")))
            if not isinstance(name, str) or not name:
                raise CitationToolError("Each output_contract list object needs a name, key, or field")
            names.append(name)
        else:
            raise CitationToolError("output_contract list items must be strings or objects")
    return list(dict.fromkeys(names))


def contract_schema(contract: object) -> Dict[str, object]:
    """Return a top-level JSON-schema-like object for supported contract shapes."""
    if isinstance(contract, list):
        if contract and all(isinstance(item, dict) for item in contract):
            return contract_schema({"fields": contract})
        names = contract_list_names(contract)
        return {"type": "object", "properties": {name: {} for name in names}, "required": names}
    if not isinstance(contract, dict):
        raise CitationToolError("output_contract must be an object or list for automatic checking")
    if isinstance(contract.get("schema"), dict):
        return contract_schema(contract["schema"])
    if "fields" in contract:
        fields = contract["fields"]
        if isinstance(fields, list) and all(isinstance(item, dict) for item in fields):
            names = contract_list_names(fields)
            if len(names) != len(fields):
                raise CitationToolError("Duplicate contract field descriptors")
            properties = {}
            required = []
            for name, descriptor in zip(names, fields):
                properties[name] = {k: v for k, v in descriptor.items() if k not in {"name", "key", "field", "required"}}
                if descriptor.get("required", True):
                    required.append(name)
            return {"type": "object", "properties": properties, "required": required,
                    "additionalProperties": contract.get("additionalProperties", True)}
        schema = contract_schema(fields)
        if "additionalProperties" in contract:
            schema["additionalProperties"] = contract["additionalProperties"]
        return schema
    if isinstance(contract.get("properties"), dict):
        required = contract.get("required", [])
        if not isinstance(required, list) or not all(isinstance(item, str) for item in required):
            raise CitationToolError("JSON-schema output_contract.required must be a string array")
        return {**contract, "required": list(dict.fromkeys(required))}
    if isinstance(contract.get("required"), list):
        required = contract["required"]
        if not all(isinstance(item, str) for item in required):
            raise CitationToolError("output_contract.required must be a string array")
        properties = {key: value for key, value in contract.items() if key not in CONTRACT_METADATA and key != "required"}
        return {**contract, "properties": properties, "required": list(dict.fromkeys(required))}
    properties = {key: value for key, value in contract.items() if key not in CONTRACT_METADATA}
    if not properties:
        raise CitationToolError("No result fields found in output_contract; perform a manual contract check")
    return {"type": "object", "properties": properties, "required": list(properties)}


def contract_field_names(contract: object) -> List[str]:
    return list(contract_schema(contract).get("required", []))


def json_type_matches(value: object, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    raise CitationToolError(f"Unsupported JSON schema type: {expected}")


def validate_contract_value(
    value: object,
    schema: object,
    path: str,
    errors: List[Dict[str, object]],
    manual: List[Dict[str, object]],
) -> None:
    """Validate supported JSON Schema constraints; never pass unknown constraints silently."""
    if schema is False:
        errors.append({"code": "false_schema", "path": path})
        return
    if isinstance(schema, str) and schema in JSON_SCHEMA_TYPES:
        schema = {"type": schema}
    if not isinstance(schema, dict) or not schema:
        return
    supported = {
        "title", "description", "type", "properties", "required", "items",
        "additionalProperties", "enum", "default", "examples", "$schema",
    }
    for keyword in schema:
        if keyword not in supported:
            manual.append({"code": "unsupported_schema_keyword", "path": path, "keyword": keyword})
    if "enum" in schema:
        choices = schema["enum"]
        if isinstance(choices, list) and not any(json_type_equal(value, choice) for choice in choices):
            errors.append({"code": "enum_mismatch", "path": path, "allowed": choices, "observed": value})
    expected = schema.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not expected_types or not all(isinstance(item, str) and item in JSON_SCHEMA_TYPES for item in expected_types):
            manual.append({"code": "unsupported_schema_type", "path": path, "type": expected})
            return
        if not any(json_type_matches(value, item) for item in expected_types):
            errors.append({"code": "field_type_mismatch", "path": path, "expected": expected, "observed_type": type(value).__name__})
            return
    if isinstance(value, dict):
        required = schema.get("required", [])
        if isinstance(required, list):
            missing = [name for name in required if name not in value]
            if missing:
                errors.append({"code": "nested_required_fields_missing", "path": path, "fields": missing})
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for name, item in value.items():
                if name in properties:
                    validate_contract_value(item, properties[name], f"{path}.{name}", errors, manual)
            if schema.get("additionalProperties") is False:
                extra = sorted(set(value) - set(properties))
                if extra:
                    errors.append({"code": "additional_fields_not_allowed", "path": path, "fields": extra})
        additional = schema.get("additionalProperties")
        if isinstance(additional, dict) and isinstance(properties, dict):
            for name in sorted(set(value) - set(properties)):
                validate_contract_value(value[name], additional, f"{path}.{name}", errors, manual)
    elif isinstance(value, list) and isinstance(schema.get("items"), (dict, bool)):
        for index, item in enumerate(value):
            validate_contract_value(item, schema["items"], f"{path}[{index}]", errors, manual)


def json_type_equal(left, right):
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(json_type_equal(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(json_type_equal(a, b) for a, b in zip(left, right))
    return left == right and (type(left) is type(right) or isinstance(left, (int, float)) and isinstance(right, (int, float)))


def artifact_paths(value: object, output_root: Path) -> List[str]:
    """Collect declared artifact paths without treating arbitrary source strings as files."""
    found: List[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            lower = key.casefold()
            if lower in {"sources", "source_records", "evidence", "uncertainties", "uncertainty", "changes", "change_log"}:
                continue
            if lower == "change_records" and not isinstance(item, str):
                continue
            is_path_key = lower in {"path", "file", "file_path", "manuscript_path", "library_path", "change_records"} or lower.endswith("_path")
            if is_path_key and isinstance(item, str) and item and not re.match(r"^[a-z]+://", item, flags=re.I):
                found.append(item)
            elif isinstance(item, (dict, list)):
                found.extend(artifact_paths(item, output_root))
    elif isinstance(value, list):
        for item in value:
            found.extend(artifact_paths(item, output_root))
    return list(dict.fromkeys(found))


def check_contract(case_path: Path, result_path: Path, output_root: Path, harness_contract: bool = False) -> Dict[str, object]:
    try:
        case = strict_json(read_text(case_path))
        result = strict_json(read_text(result_path))
    except json.JSONDecodeError as exc:
        raise CitationToolError(f"Invalid case or result JSON: {exc}") from exc
    if not isinstance(case, dict) or not isinstance(result, dict):
        raise CitationToolError("case.json and result.json must contain top-level objects")
    errors: List[Dict[str, object]] = []
    warnings: List[Dict[str, object]] = []
    manual: List[Dict[str, object]] = []
    expected_case_id = case.get("case_id", case.get("id"))
    if expected_case_id is None:
        errors.append({"code": "case_id_missing_from_case", "message": "The case has neither case_id nor id"})
    if "case_id" not in result:
        errors.append({"code": "case_id_missing_from_result", "message": "result.json must contain case_id"})
    elif expected_case_id is not None and (type(result["case_id"]) is not type(expected_case_id) or result["case_id"] != expected_case_id):
        errors.append({"code": "case_id_mismatch", "expected": expected_case_id, "observed": result["case_id"]})
    schema: Optional[Dict[str, object]] = None
    if "output_contract" not in case:
        errors.append({"code": "output_contract_missing", "message": "case.json has no output_contract"})
        required: List[str] = []
    else:
        schema = contract_schema(case["output_contract"])
        if harness_contract:
            schema["required"] = list(dict.fromkeys(schema.get("required", []) + list(schema.get("properties", {}))))
        required = list(schema.get("required", []))
    missing = [name for name in required if name not in result]
    if missing:
        errors.append({"code": "required_fields_missing", "fields": missing})
    if schema is not None and isinstance(schema.get("properties"), dict):
        # case_id is a reserved runtime field even for field-list contracts.
        schema["properties"].setdefault("case_id", {})
        validate_contract_value(result, schema, "$", errors, manual)
    if result.get("status") == "in_progress":
        errors.append({"code": "status_still_in_progress", "message": "Final result cannot remain in_progress"})
    resolved_root = output_root.resolve()
    checked_paths: List[Dict[str, object]] = []
    for raw_path in artifact_paths(result, resolved_root):
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = resolved_root / candidate
        try:
            resolved = candidate.resolve()
            resolved.relative_to(resolved_root)
        except (OSError, ValueError):
            errors.append({"code": "artifact_outside_output", "path": raw_path})
            continue
        exists = resolved.is_file()
        checked_paths.append({"path": raw_path, "resolved": str(resolved), "exists": exists})
        if not exists:
            errors.append({"code": "artifact_missing", "path": raw_path})
    if not any(key in result for key in ("uncertainties", "uncertainty")):
        warnings.append({"code": "uncertainty_field_not_detected", "message": "Confirm that the case-specific contract records uncertainty"})
    if not any(key in result for key in ("sources", "source_records", "evidence")):
        warnings.append({"code": "source_field_not_detected", "message": "Confirm that the case-specific contract records sources/evidence"})
    if not any(key in result for key in ("change_records", "changes", "change_log")):
        warnings.append({"code": "change_field_not_detected", "message": "Confirm that the case-specific contract links change records"})
    return {
        "case": str(case_path), "result": str(result_path), "output_root": str(resolved_root),
        "required_fields": required, "artifact_paths": checked_paths,
        "errors": errors, "warnings": warnings, "manual_checks": manual,
        "status": "failed" if errors else ("manual_review_required" if manual else "passed"),
    }


def _placeholder_value(key: str, prop: object) -> object:
    if key == "status":
        if isinstance(prop, dict) and isinstance(prop.get("enum"), list) and prop["enum"]:
            return next((value for value in ("in_progress", "partial", "pending") if value in prop["enum"]), None)
        return "in_progress"
    if not isinstance(prop, dict):
        return None
    t = prop.get("type")
    types = t if isinstance(t, list) else ([t] if isinstance(t, str) else [])
    if "null" in types:
        return None
    if "array" in types:
        return []
    if "object" in types:
        return {}
    if "string" in types:
        if isinstance(prop.get("enum"), list) and prop["enum"]:
            return None
        return ""
    return None


def command_init(args: argparse.Namespace) -> int:
    case = strict_json(read_text(args.case))
    if not isinstance(case, dict):
        raise CitationToolError("case.json must contain a top-level object")
    case_id = case.get("case_id", case.get("id"))
    input_root = args.input_root.expanduser().resolve()
    work_dir = args.work_dir.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    if not input_root.is_dir():
        raise CitationToolError(f"input directory does not exist: {input_root}")
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    manuscript_exts = {".md", ".txt", ".tex", ".ltx", ".docx", ".html", ".htm"}
    library_exts = {".bib", ".ris", ".enw", ".nbib", ".csl"}
    manuscripts: List[Dict[str, object]] = []
    libraries: List[Dict[str, object]] = []
    other_files: List[Dict[str, object]] = []
    if input_root.is_dir():
        for p in sorted(input_root.rglob("*")):
            if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(input_root):
                continue
            if any(p.resolve().is_relative_to(generated) for generated in (work_dir, output_dir) if generated != input_root):
                continue
            rel = p.relative_to(input_root).as_posix()
            h = hashlib.sha256()
            with p.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            rec = {"path": str(p), "relative_path": rel, "size_bytes": p.stat().st_size, "sha256": h.hexdigest(), "suffix": p.suffix.lower()}
            if p.name == "case.json" or p.name == "task.md":
                other_files.append(rec)
            elif p.suffix.lower() in library_exts or (p.suffix.lower() == ".json" and any(k in p.name.lower() for k in ("ref", "bib", "csl", "lib"))):
                libraries.append(rec)
            elif p.suffix.lower() in manuscript_exts:
                manuscripts.append(rec)
            else:
                other_files.append(rec)

    snapshot_path = work_dir / "input_snapshot.json"
    write_json(snapshot_path, {
        "case_id": case_id,
        "input_root": str(input_root),
        "manuscripts": manuscripts,
        "libraries": libraries,
        "other_files": other_files,
    }, force=True)

    result_path = output_dir / "result.json"
    if result_path.exists():
        checkpoint = "preserved_existing"
    else:
        schema = contract_schema(case.get("output_contract", {})) if "output_contract" in case else {"properties": {}, "required": [], "additionalProperties": True}
        early: Dict[str, object] = {}
        if case_id is not None:
            early["case_id"] = case_id
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if isinstance(props, dict):
            for k, prop in props.items():
                if k != "case_id":
                    early[k] = _placeholder_value(k, prop)
        for req in schema.get("required", []) if isinstance(schema, dict) else []:
            if req not in early:
                early[req] = _placeholder_value(req, props.get(req) if isinstance(props, dict) else None)
        if schema.get("additionalProperties") is not False:
            early.setdefault("status", "in_progress")
            early.setdefault("uncertainties", ["Early initialization checkpoint; citation audit and verification in progress."])
        write_json(result_path, early, force=False)
        checkpoint = "created_partial"

    print(json.dumps({
        "case_id": case_id,
        "manuscript_count": len(manuscripts),
        "library_count": len(libraries),
        "snapshot": str(snapshot_path),
        "result_checkpoint": checkpoint,
    }, ensure_ascii=False, indent=2))
    return 0


def command_contract(args: argparse.Namespace) -> int:
    report = check_contract(args.case, args.result, args.output_root, args.harness_contract)
    write_json(args.report, report, args.force)
    print(json.dumps({"report": str(args.report), "status": report["status"], "errors": len(report["errors"]), "warnings": len(report["warnings"]), "manual_checks": len(report["manual_checks"])}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    audit = subparsers.add_parser("audit", help="Audit a manuscript and one or more reference libraries")
    audit.add_argument("--manuscript", type=Path, required=True)
    audit.add_argument("--library", type=Path, action="append", required=True)
    audit.add_argument("--output", type=Path, required=True)
    audit.add_argument("--force", action="store_true", help="Allow replacing an existing JSON audit")
    audit.set_defaults(func=command_audit)

    renumber = subparsers.add_parser("renumber", help="Renumber plain-text numeric citations by first appearance")
    renumber.add_argument("--manuscript", type=Path, required=True)
    renumber.add_argument("--output", type=Path, required=True)
    renumber.add_argument("--mapping", type=Path, required=True)
    renumber.add_argument("--uncited", choices=("error", "keep", "drop"), default="error")
    renumber.add_argument("--merge-label", action="append", default=[], metavar="DUPLICATE=RETAINED",
                          help="Apply a previously verified duplicate merge while rewriting references")
    renumber.add_argument("--force", action="store_true", help="Allow replacing an existing mapping; manuscript outputs are never overwritten")
    renumber.set_defaults(func=command_renumber)

    snapshot = subparsers.add_parser("snapshot", help="Hash input files into a reproducibility manifest")
    snapshot.add_argument("--output", type=Path, required=True)
    snapshot.add_argument("--force", action="store_true")
    snapshot.add_argument("inputs", type=Path, nargs="+")
    snapshot.set_defaults(func=command_snapshot)

    init_cmd = subparsers.add_parser("init", help="Snapshot inputs and create non-overwriting early partial result.json")
    init_cmd.add_argument("--case", type=Path, required=True)
    init_cmd.add_argument("--input-root", type=Path, required=True)
    init_cmd.add_argument("--work-dir", type=Path, required=True)
    init_cmd.add_argument("--output-dir", type=Path, required=True)
    init_cmd.set_defaults(func=command_init)

    contract = subparsers.add_parser("contract-check", help="Check result.json against explicit case contract fields")
    contract.add_argument("--case", type=Path, required=True)
    contract.add_argument("--result", type=Path, required=True)
    contract.add_argument("--output-root", type=Path, required=True)
    contract.add_argument("--report", type=Path, required=True)
    contract.add_argument("--force", action="store_true")
    contract.add_argument("--harness-contract", action="store_true", help="Retain every original top-level field under the Bohrium runtime contract")
    contract.set_defaults(func=command_contract)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        inputs = []
        for key in ("manuscript", "library", "inputs", "case", "result"):
            value = getattr(args, key, None)
            if isinstance(value, Path): inputs.append(value.resolve())
            elif isinstance(value, list): inputs.extend(path.resolve() for path in value)
        outputs = [getattr(args, key).resolve() for key in ("output", "mapping", "report") if isinstance(getattr(args, key, None), Path)]
        if len(outputs) != len(set(outputs)) or any(path in inputs for path in outputs):
            raise CitationToolError("Output paths must be distinct and must not overwrite input files, even with --force")
        outcome = args.func(args)
        return int(outcome) if outcome is not None else 0
    except CitationToolError as exc:
        print(f"citation_audit: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
