#!/usr/bin/env python3
"""Index paragraph-, table-, figure-, and page-level evidence from scientific materials.

Supports multi-paper JSON (including JATS paragraph IDs, tables, figures, abstracts,
and custom filenames), JATS XML, Markdown/plain text, and optional PDF extraction.
Enforces strict DOI <-> source_id isolation, preserves conflicting paragraph text
variants, and records missing materials or parse failures without crashing valid papers.
"""

import argparse
import contextlib
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True

DEFAULT_MATERIALS = (
    "primary-material.json",
    "secondary-material.json",
    "material.json",
)
CONTROL_JSON_NAMES = {
    "case.json",
    "corpus-manifest.json",
    "manifest.json",
    "metadata.json",
    "schema.json",
    "task.json",
    "config.json",
    "output_contract.json",
}
CONTROL_TEXT_NAMES = {
    "task.md",
    "readme.md",
    "prompt.md",
    "instructions.md",
    "notes.md",
    "github_url.txt",
    "license.txt",
}
TEXT_KEYS = ("text", "paragraph_text", "content", "body", "value", "caption", "markdown")
PARAGRAPH_KEYS = (
    "paragraph_id",
    "para_id",
    "pid",
    "xml_id",
    "jats_id",
    "block_id",
    "chunk_id",
    "table_id",
    "figure_id",
    "fig_id",
    "equation_id",
)
SOURCE_KEYS = ("source_id", "paper_id", "document_id")
SECTION_KEYS = ("section", "section_title", "section_name", "heading")
FILE_REF_KEYS = ("material_path", "file", "path", "filename", "file_path", "json_path", "pdf_path", "xml_path")
BIBLIOGRAPHY_KEYS = {"references", "ref_list", "ref-list", "bibliography", "cited_works", "citations"}


def load_json(path):
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def normalize_space(value):
    return " ".join(str(value).split())


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def scalar_string(value):
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        text = str(value).strip()
        return text if text else None
    return None


def author_names(value):
    if isinstance(value, str):
        return [value]
    if not isinstance(value, list):
        return []
    names = []
    for item in value:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            name = item.get("name") or item.get("full_name")
            if not name:
                given = item.get("given") or item.get("given_name") or item.get("given-names") or ""
                family = item.get("family") or item.get("family_name") or item.get("surname") or ""
                name = normalize_space(f"{given} {family}")
            if name:
                names.append(str(name))
    return names


def metadata_records(value, path="$"):
    """Yield only records that carry their own document-level identifier."""
    if isinstance(value, dict):
        if any(key in value for key in SOURCE_KEYS) and any(
            key in value for key in ("doi", "DOI", "title", *FILE_REF_KEYS)
        ):
            yield value
        for key, child in value.items():
            yield from metadata_records(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from metadata_records(child, f"{path}[{index}]")


def record_source_id(record):
    for key in SOURCE_KEYS:
        value = scalar_string(record.get(key))
        if value:
            return value
    return None


def canonical_doi(value):
    if value is None:
        return None
    doi = str(value).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]
    return doi.rstrip("/") or None


def record_doi(record):
    for key in ("doi", "DOI"):
        value = scalar_string(record.get(key))
        if value:
            return value.strip()
    return None


def top_level_metadata(data):
    if not isinstance(data, dict):
        return {}
    result = {}
    containers = [data]
    for nested_key in ("metadata", "article_meta", "article-meta", "front"):
        nested = data.get(nested_key)
        if isinstance(nested, dict):
            nested_sid = record_source_id(nested)
            top_sid = record_source_id(data)
            if not nested_sid or not top_sid or nested_sid == top_sid:
                containers.append(nested)
    for box in containers:
        for key in ("source_id", "paper_id", "document_id", "doi", "DOI", "title", "license", "licence"):
            if key not in result:
                value = scalar_string(box.get(key))
                if value:
                    result[key] = value
        if "authors" not in result:
            authors = author_names(box.get("authors"))
            if authors:
                result["authors"] = authors
    return result


def text_from_record(record):
    for key in TEXT_KEYS:
        value = record.get(key)
        if isinstance(value, str) and normalize_space(value):
            return normalize_space(value), key
        if isinstance(value, list) and value and all(isinstance(x, str) for x in value):
            joined = normalize_space(" ".join(value))
            if joined:
                return joined, key
    return None, None


def paragraph_id_from_record(record, has_text):
    for key in PARAGRAPH_KEYS:
        value = scalar_string(record.get(key))
        if value:
            return value, key
    if has_text:
        value = scalar_string(record.get("id"))
        if value:
            return value, "id"
    return None, None


def linearize_table_record(record):
    parts = []
    label = scalar_string(record.get("label")) or scalar_string(record.get("table_id")) or scalar_string(record.get("id"))
    caption = scalar_string(record.get("caption")) or scalar_string(record.get("title"))
    if label:
        parts.append(label)
    if caption:
        parts.append(caption)
    headers = record.get("headers") or record.get("columns")
    if isinstance(headers, list) and headers:
        parts.append(" | ".join(normalize_space(h) for h in headers))
    rows = record.get("rows")
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, list):
                parts.append(" | ".join(normalize_space(cell) for cell in row))
            elif isinstance(row, dict):
                parts.append(" | ".join(f"{k}: {normalize_space(v)}" for k, v in row.items()))
            elif isinstance(row, str):
                parts.append(normalize_space(row))
    raw_text = record.get("text") or record.get("markdown") or record.get("content")
    if isinstance(raw_text, str) and normalize_space(raw_text) and normalize_space(raw_text) not in parts:
        parts.append(normalize_space(raw_text))
    return normalize_space(" ; ".join(p for p in parts if p))


def extract_paragraphs(data, default_source=None, doi_to_source=None, derived_doi_to_source=None, derived_meta=None):
    records = []
    skipped = []
    doi_to_source = doi_to_source or {}
    source_to_doi = {source: doi for doi, source in doi_to_source.items()}
    if derived_doi_to_source is None:
        derived_doi_to_source = {}

    def resolve_local_source(value, inherited_source, json_path):
        local_source = inherited_source
        explicit_source = None
        for key in SOURCE_KEYS:
            candidate = scalar_string(value.get(key))
            if candidate:
                explicit_source = candidate
                break
        own_doi = canonical_doi(record_doi(value))
        mapped_source = doi_to_source.get(own_doi) if own_doi else None
        if own_doi:
            # A DOI marks a document boundary. Never inherit a parent paper's
            # source through a nested record carrying a different DOI.
            if mapped_source:
                if explicit_source and explicit_source != mapped_source:
                    skipped.append(
                        {"json_path": json_path, "reason": f"source_id {explicit_source} conflicts with DOI mapping {mapped_source}"}
                    )
                    return None, True
                local_source = mapped_source
            elif explicit_source:
                indexed_doi = source_to_doi.get(explicit_source)
                if indexed_doi and own_doi != indexed_doi:
                    skipped.append(
                        {
                            "json_path": json_path,
                            "reason": f"source_id {explicit_source} has registered DOI {indexed_doi}, not {own_doi}",
                        }
                    )
                    return None, True
                local_source = explicit_source
            elif not doi_to_source:
                if own_doi not in derived_doi_to_source:
                    slug = re.sub(r"[^a-z0-9]+", "-", own_doi.split("/")[-1].lower())[:24].strip("-") or "paper"
                    candidate_sid = f"doi-{len(derived_doi_to_source) + 1}-{slug}"
                    existing_sids = set(derived_doi_to_source.values())
                    while candidate_sid in existing_sids:
                        candidate_sid += "-x"
                    derived_doi_to_source[own_doi] = candidate_sid
                local_source = derived_doi_to_source[own_doi]
                if derived_meta is not None:
                    box = top_level_metadata(value)
                    cur_m = derived_meta.setdefault(local_source, {"source_id": local_source, "doi": record_doi(value) or own_doi})
                    if box.get("title") and not cur_m.get("title"):
                        cur_m["title"] = box["title"]
                    if box.get("authors") and not cur_m.get("authors"):
                        cur_m["authors"] = box["authors"]
            else:
                skipped.append(
                    {"json_path": json_path, "reason": f"document DOI {own_doi} has no manifest source_id; parent source not inherited"}
                )
                local_source = None
        elif explicit_source:
            local_source = explicit_source
        return local_source, False

    def walk(value, source_id, section, json_path):
        if isinstance(value, dict):
            local_source, abort = resolve_local_source(value, source_id, json_path)
            if abort:
                return
            local_section = section
            for key in SECTION_KEYS:
                candidate = scalar_string(value.get(key))
                if candidate:
                    local_section = candidate
                    break

            # Index explicit string abstract if present at document level
            if isinstance(value.get("abstract"), str) and normalize_space(value["abstract"]):
                if local_source:
                    records.append(
                        {
                            "source_id": local_source,
                            "paragraph_id": "abstract",
                            "section": "Abstract",
                            "locator_type": "abstract",
                            "text": normalize_space(value["abstract"]),
                            "json_path": f"{json_path}.abstract",
                            "id_field": "abstract",
                            "text_field": "abstract",
                        }
                    )

            # Index structured tables (if rows/headers/caption present without standard paragraph_id)
            if isinstance(value.get("tables"), list):
                for idx, tbl in enumerate(value["tables"]):
                    if isinstance(tbl, dict):
                        tbl_source, tbl_abort = resolve_local_source(tbl, local_source, f"{json_path}.tables[{idx}]")
                        if tbl_abort or not tbl_source:
                            continue
                        tid = (
                            scalar_string(tbl.get("table_id"))
                            or scalar_string(tbl.get("paragraph_id"))
                            or scalar_string(tbl.get("id"))
                            or f"table-{idx + 1}"
                        )
                        ttext = linearize_table_record(tbl)
                        if ttext:
                            records.append(
                                {
                                    "source_id": tbl_source,
                                    "paragraph_id": tid,
                                    "section": scalar_string(tbl.get("section")) or local_section or "Tables",
                                    "locator_type": "table",
                                    "table_or_figure": tid,
                                    "text": ttext,
                                    "json_path": f"{json_path}.tables[{idx}]",
                                    "id_field": "table_id",
                                    "text_field": "linearized_table",
                                }
                            )

            # Index structured figures
            if isinstance(value.get("figures"), list):
                for idx, fig in enumerate(value["figures"]):
                    if isinstance(fig, dict):
                        fig_source, fig_abort = resolve_local_source(fig, local_source, f"{json_path}.figures[{idx}]")
                        if fig_abort or not fig_source:
                            continue
                        fid = (
                            scalar_string(fig.get("figure_id"))
                            or scalar_string(fig.get("fig_id"))
                            or scalar_string(fig.get("paragraph_id"))
                            or scalar_string(fig.get("id"))
                            or f"fig-{idx + 1}"
                        )
                        caption = (
                            scalar_string(fig.get("caption"))
                            or scalar_string(fig.get("text"))
                            or scalar_string(fig.get("description"))
                        )
                        label = scalar_string(fig.get("label"))
                        ftext = normalize_space(f"{label}: {caption}" if label and caption and label not in caption else (caption or ""))
                        if ftext:
                            records.append(
                                {
                                    "source_id": fig_source,
                                    "paragraph_id": fid,
                                    "section": scalar_string(fig.get("section")) or local_section or "Figures",
                                    "locator_type": "figure",
                                    "table_or_figure": fid,
                                    "text": ftext,
                                    "json_path": f"{json_path}.figures[{idx}]",
                                    "id_field": "figure_id",
                                    "text_field": "caption",
                                }
                            )

            # Index page-structured records if explicit page number is provided without paragraph_id
            text, text_key = text_from_record(value)
            paragraph_id, id_key = paragraph_id_from_record(value, text is not None)
            page_num = value.get("page") if "page" in value else value.get("page_number")
            locator_type = "jats_paragraph"
            if not paragraph_id and text is not None and isinstance(page_num, (int, str)) and str(page_num).strip():
                paragraph_id = f"page-{str(page_num).strip()}"
                id_key = "page"
                locator_type = "pdf_page"
            elif id_key in ("table_id",):
                locator_type = "table"
            elif id_key in ("figure_id", "fig_id"):
                locator_type = "figure"
            elif id_key in ("equation_id",):
                locator_type = "equation"

            if text is not None and paragraph_id:
                if local_source:
                    rec = {
                        "source_id": local_source,
                        "paragraph_id": paragraph_id,
                        "section": local_section,
                        "locator_type": locator_type,
                        "text": text,
                        "json_path": json_path,
                        "id_field": id_key,
                        "text_field": text_key,
                    }
                    if isinstance(page_num, (int, str)) and str(page_num).strip():
                        rec["page"] = page_num
                    records.append(rec)
                else:
                    skipped.append({"json_path": json_path, "reason": "paragraph has no explicit source_id"})
            elif text is not None and text_key in ("text", "paragraph_text"):
                skipped.append({"json_path": json_path, "reason": "text record has no explicit paragraph_id"})

            # Index plain string list under "paragraphs" only if strings (not dicts) and local_source exists
            if isinstance(value.get("paragraphs"), list) and value["paragraphs"] and all(
                isinstance(item, str) for item in value["paragraphs"]
            ):
                if local_source:
                    sec_slug = re.sub(r"[^a-z0-9]+", "-", (local_section or "body").lower()).strip("-") or "body"
                    for idx, raw_p in enumerate(value["paragraphs"], 1):
                        cleaned = normalize_space(raw_p)
                        if cleaned:
                            records.append(
                                {
                                    "source_id": local_source,
                                    "paragraph_id": f"{sec_slug}-p{idx}",
                                    "section": local_section,
                                    "locator_type": "section_paragraph",
                                    "text": cleaned,
                                    "json_path": f"{json_path}.paragraphs[{idx - 1}]",
                                    "id_field": "synthesized_section_index",
                                    "text_field": "paragraphs",
                                }
                            )
                else:
                    skipped.append({"json_path": f"{json_path}.paragraphs", "reason": "string paragraphs have no explicit source_id"})

            for key, child in value.items():
                if key.lower() in BIBLIOGRAPHY_KEYS:
                    continue
                if key == "abstract" and isinstance(child, str):
                    continue
                if key in ("tables", "figures") and isinstance(child, list):
                    continue
                if key == "paragraphs" and isinstance(child, list) and child and all(isinstance(x, str) for x in child):
                    continue
                if key in TEXT_KEYS and isinstance(child, (str, list)):
                    continue
                next_section = "Abstract" if key == "abstract" else local_section
                walk(child, local_source, next_section, f"{json_path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, source_id, section, f"{json_path}[{index}]")

    walk(data, default_source, None, "$")
    return records, skipped


def _xml_text(elem):
    return normalize_space("".join(elem.itertext()))


def _local_tag(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_jats_xml(path, fallback_source_id=None, doi_to_source=None):
    """Parse JATS XML into metadata + paragraph/table/figure records."""
    doi_to_source = doi_to_source or {}
    tree = ET.parse(path)
    root = tree.getroot()

    doi = None
    title = None
    authors = []
    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag == "article-id" and elem.attrib.get("pub-id-type") == "doi" and not doi:
            doi = _xml_text(elem) or None
        elif tag == "article-title" and not title:
            title = _xml_text(elem) or None
        elif tag == "contrib" and elem.attrib.get("contrib-type", "author") == "author":
            surname = ""
            given = ""
            for child in elem.iter():
                ctag = _local_tag(child.tag)
                if ctag == "surname":
                    surname = _xml_text(child)
                elif ctag == "given-names":
                    given = _xml_text(child)
            full = normalize_space(f"{given} {surname}")
            if full:
                authors.append(full)

    can_doi = canonical_doi(doi)
    source_id = doi_to_source.get(can_doi) if can_doi else None
    if not source_id:
        source_id = fallback_source_id or path.stem

    records = []
    para_counter = 0

    def walk_xml(elem, section):
        nonlocal para_counter
        tag = _local_tag(elem.tag)
        if tag in ("ref-list", "back"):
            return
        local_sec = section
        if tag == "abstract":
            local_sec = "Abstract"
        elif tag == "sec":
            for child in elem:
                if _local_tag(child.tag) == "title":
                    t = _xml_text(child)
                    if t:
                        local_sec = t
                    break
        elif tag == "table-wrap":
            tid = elem.attrib.get("id") or f"xml-table-{len(records) + 1}"
            text = _xml_text(elem)
            if text:
                records.append(
                    {
                        "source_id": source_id,
                        "paragraph_id": tid,
                        "section": local_sec or "Tables",
                        "locator_type": "table",
                        "table_or_figure": tid,
                        "text": text,
                        "json_path": f"xml://table-wrap[@id='{tid}']",
                        "id_field": "xml:id",
                        "text_field": "xml:table-wrap",
                        "material_path": str(path),
                    }
                )
            return
        elif tag == "fig":
            fid = elem.attrib.get("id") or f"xml-fig-{len(records) + 1}"
            text = _xml_text(elem)
            if text:
                records.append(
                    {
                        "source_id": source_id,
                        "paragraph_id": fid,
                        "section": local_sec or "Figures",
                        "locator_type": "figure",
                        "table_or_figure": fid,
                        "text": text,
                        "json_path": f"xml://fig[@id='{fid}']",
                        "id_field": "xml:id",
                        "text_field": "xml:fig",
                        "material_path": str(path),
                    }
                )
            return
        elif tag == "p":
            text = _xml_text(elem)
            if text:
                para_counter += 1
                pid = elem.attrib.get("id") or f"xml-p{para_counter}"
                records.append(
                    {
                        "source_id": source_id,
                        "paragraph_id": pid,
                        "section": local_sec,
                        "locator_type": "abstract" if local_sec == "Abstract" else "xml_paragraph",
                        "text": text,
                        "json_path": f"xml://p[@id='{pid}']",
                        "id_field": "xml:id" if elem.attrib.get("id") else "xml:seq",
                        "text_field": "xml:p",
                        "material_path": str(path),
                    }
                )
            return
        for child in elem:
            walk_xml(child, local_sec)

    walk_xml(root, None)
    metadata = {"source_id": source_id}
    if doi:
        metadata["doi"] = doi
    if title:
        metadata["title"] = title
    if authors:
        metadata["authors"] = authors
    return metadata, records


def parse_markdown_or_text(path, source_id):
    raw = path.read_text(encoding="utf-8-sig")
    lines = raw.splitlines()
    title = None
    section = "Body"
    buf = []
    records = []
    sec_counts = {}

    section_index = 0

    def flush():
        nonlocal buf
        text = normalize_space(" ".join(buf))
        buf = []
        if not text:
            return
        slug = re.sub(r"[^a-z0-9]+", "-", section.lower()).strip("-") or f"sec{section_index or 1}"
        sec_counts[slug] = sec_counts.get(slug, 0) + 1
        pid = f"{slug}-p{sec_counts[slug]}"
        records.append(
            {
                "source_id": source_id,
                "paragraph_id": pid,
                "section": section,
                "locator_type": "section_paragraph",
                "text": text,
                "json_path": f"text://{pid}",
                "id_field": "section_paragraph",
                "text_field": "text",
                "material_path": str(path),
            }
        )

    for line in lines:
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if heading:
            flush()
            section_index += 1
            level = len(heading.group(1))
            heading_text = normalize_space(heading.group(2))
            if level == 1 and not title:
                title = heading_text
            section = heading_text
        elif not line.strip():
            flush()
        else:
            buf.append(line.strip())
    flush()

    doi_match = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", raw)
    metadata = {"source_id": source_id, "title": title or path.stem}
    if doi_match:
        metadata["doi"] = doi_match.group(0).rstrip(".,;)")
    return metadata, records


def parse_pdf(path, source_id):
    """Extract page/paragraph records from PDF using PyMuPDF or pypdf if available."""
    pages_text = []
    backend = None
    last_error = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            import pymupdf
        with pymupdf.open(str(path)) as doc:
            backend = "pymupdf"
            for page_index, page in enumerate(doc, 1):
                pages_text.append((page_index, page.get_text("text") or ""))
    except Exception as exc:
        last_error = f"pymupdf: {exc}"
        try:
            import pypdf
            reader = pypdf.PdfReader(str(path))
            backend = "pypdf"
            for page_index, page in enumerate(reader.pages, 1):
                pages_text.append((page_index, page.extract_text() or ""))
        except Exception as exc2:
            raise RuntimeError(f"PDF extraction unavailable or failed ({last_error}; pypdf: {exc2})") from exc2

    records = []
    full_text_parts = []
    for page_num, text in pages_text:
        blocks = [normalize_space(b) for b in re.split(r"\n\s*\n+", text) if normalize_space(b)]
        if not blocks and normalize_space(text):
            blocks = [normalize_space(text)]
        for idx, block in enumerate(blocks, 1):
            full_text_parts.append(block)
            records.append(
                {
                    "source_id": source_id,
                    "paragraph_id": f"page-{page_num}-p{idx}",
                    "section": f"Page {page_num}",
                    "locator_type": "pdf_page",
                    "page": page_num,
                    "text": block,
                    "json_path": f"pdf://page/{page_num}/p/{idx}",
                    "id_field": "pdf_page",
                    "text_field": backend or "pdf",
                    "material_path": str(path),
                }
            )
    if not records:
        raise RuntimeError("PDF parsed with zero extractable text (possibly scanned image-only PDF requiring OCR)")
    joined = "\n".join(full_text_parts[:5])
    doi_match = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", joined)
    metadata = {"source_id": source_id, "title": path.stem}
    if doi_match:
        metadata["doi"] = doi_match.group(0).rstrip(".,;)")
    return metadata, records


def _resolve_manifest_file(input_dir, ref_value):
    candidate = Path(ref_value)
    if candidate.is_absolute():
        return candidate
    direct = input_dir / candidate
    if direct.exists():
        return direct
    by_name = input_dir / candidate.name
    if by_name.exists():
        return by_name
    return direct


PAPER_JSON_KEYS = (
    "paragraphs",
    "sections",
    "pages",
    "documents",
    "papers",
    "abstract",
    "tables",
    "body",
    "body_text",
    "full_text",
    "chunks",
    "passages",
)


def _iter_scan_files(input_dir, max_depth=3):
    """Yield (resolved_path, is_subdir) for files up to max_depth, skipping hidden/work/output dirs."""
    skip_dirs = {"work", "output", "__pycache__", ".git", ".venv", "node_modules"}
    found = []

    def walk_dir(cur_dir, depth):
        if depth > max_depth:
            return
        try:
            entries = sorted(cur_dir.iterdir(), key=lambda p: (not p.is_file(), p.name.lower()))
        except OSError:
            return
        for entry in entries:
            name_low = entry.name.lower()
            if entry.is_dir():
                if entry.name.startswith(".") or name_low in skip_dirs:
                    continue
                walk_dir(entry, depth + 1)
            elif entry.is_file():
                found.append((entry.resolve(), depth > 0))

    walk_dir(input_dir, 0)
    return found


def _looks_like_paper_json(probe):
    if isinstance(probe, dict):
        return any(k in probe for k in PAPER_JSON_KEYS)
    if isinstance(probe, list) and probe:
        return any(isinstance(item, dict) and any(k in item for k in ("text", "paragraph_text", "content", "paragraphs")) for item in probe)
    return False


def _load_jsonl_as_paper(path):
    items = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            s = line.strip()
            if not s:
                continue
            items.append(json.loads(s))
    if len(items) == 1 and isinstance(items[0], dict) and any(k in items[0] for k in PAPER_JSON_KEYS):
        return items[0]
    return {"paragraphs": items}


def _fallback_extract_sections(data, source_id):
    """Extract paragraph records from non-JATS section/body/chunk JSON layouts when JATS IDs are absent."""
    records = []
    if not isinstance(data, dict) or not source_id:
        return records

    sec_counts = {}

    def emit(section_name, raw_text, json_path):
        cleaned = normalize_space(raw_text)
        if not cleaned:
            return
        sec_label = section_name or "Body"
        sec_idx = sec_counts.setdefault("_order", {}).setdefault(sec_label, len(sec_counts.get("_order", {})) + 1)
        p_idx = sec_counts.get(sec_label, 0) + 1
        sec_counts[sec_label] = p_idx
        pid = f"sec{sec_idx}-p{p_idx}"
        records.append(
            {
                "source_id": source_id,
                "paragraph_id": pid,
                "section": sec_label,
                "locator_type": "section_paragraph",
                "text": cleaned,
                "json_path": json_path,
                "id_field": "synthesized_section_index",
                "text_field": "fallback_text",
            }
        )

    def emit_blocks(section_name, text_or_list, base_path):
        if isinstance(text_or_list, str):
            for idx, blk in enumerate(re.split(r"\n\s*\n+", text_or_list), 1):
                emit(section_name, blk, f"{base_path}[{idx - 1}]")
        elif isinstance(text_or_list, list):
            for idx, item in enumerate(text_or_list):
                if isinstance(item, str):
                    emit(section_name, item, f"{base_path}[{idx}]")
                elif isinstance(item, dict):
                    t, _ = text_from_record(item)
                    if t:
                        emit(scalar_string(item.get("section") or item.get("heading") or item.get("title")) or section_name, t, f"{base_path}[{idx}]")

    for key in ("full_text", "body_text", "body"):
        val = data.get(key)
        if isinstance(val, (str, list)):
            emit_blocks("Body", val, f"$.{key}")

    for list_key in ("sections", "chunks", "passages"):
        items = data.get(list_key)
        if not isinstance(items, list):
            continue
        for idx, item in enumerate(items):
            if isinstance(item, str):
                emit("Body", item, f"$.{list_key}[{idx}]")
            elif isinstance(item, dict):
                sec = None
                for sk in (*SECTION_KEYS, "title"):
                    sec = scalar_string(item.get(sk))
                    if sec:
                        break
                t, _ = text_from_record(item)
                if t:
                    emit(sec or "Body", t, f"$.{list_key}[{idx}]")
                for subk in ("paragraphs", "chunks", "sentences"):
                    if isinstance(item.get(subk), (list, str)):
                        emit_blocks(sec or "Body", item[subk], f"$.{list_key}[{idx}].{subk}")
    return records


def build_index(input_dir, explicit_materials, include_extra_formats=True):
    input_dir = Path(input_dir).resolve()
    manifest_path = input_dir / "corpus-manifest.json"
    manifest_records = []
    errors = []
    warnings = []
    missing_materials = []
    parse_failures = []
    supplementary_xml = []

    if manifest_path.exists():
        try:
            manifest = load_json(manifest_path)
            manifest_records = list(metadata_records(manifest))
            if isinstance(manifest, dict) and record_doi(manifest):
                manifest_records.append(manifest)
        except Exception as exc:
            errors.append(f"Cannot parse {manifest_path}: {exc}")
    else:
        warnings.append("corpus-manifest.json is absent; source metadata may be incomplete")

    by_source = {}
    by_doi = {}
    manifest_file_map = {}
    for record in manifest_records:
        source_id = record_source_id(record)
        doi = canonical_doi(record_doi(record))
        if source_id:
            first_doi = canonical_doi(record_doi(by_source.get(source_id, {})))
            if first_doi and doi and first_doi != doi:
                errors.append(f"Manifest source_id {source_id} has conflicting DOIs: {first_doi}, {doi}")
                continue
            if doi and doi in by_doi and by_doi[doi] != source_id:
                errors.append(f"Manifest DOI {doi} has multiple source IDs: {by_doi[doi]}, {source_id}")
                continue
            if source_id not in by_source or doi:
                by_source[source_id] = record
            if doi:
                by_doi[doi] = source_id
            for fkey in FILE_REF_KEYS:
                fval = scalar_string(record.get(fkey))
                if fval:
                    resolved = _resolve_manifest_file(input_dir, fval)
                    manifest_file_map[str(resolved.resolve())] = source_id
                    if not resolved.exists() and not explicit_materials:
                        missing_materials.append(
                            {
                                "source_id": source_id,
                                "expected_path": str(resolved),
                                "referenced_in": str(manifest_path),
                                "reason": f"Manifest references missing material file: {fval}",
                            }
                        )
                        warnings.append(f"Manifest source {source_id} references missing file: {fval}")

    json_paths = []
    xml_paths = []
    text_paths = []
    pdf_paths = []

    if explicit_materials:
        for item in explicit_materials:
            p = Path(item).resolve()
            suffix = p.suffix.lower()
            if suffix == ".xml":
                xml_paths.append(p)
            elif suffix in (".md", ".txt"):
                text_paths.append(p)
            elif suffix == ".pdf":
                pdf_paths.append(p)
            else:
                json_paths.append(p)
    else:
        for name in DEFAULT_MATERIALS:
            p = input_dir / name
            if p.exists():
                json_paths.append(p.resolve())
        # Manifest-referenced existing files
        for raw_path in manifest_file_map:
            p = Path(raw_path)
            if not p.exists():
                continue
            suffix = p.suffix.lower()
            if suffix == ".json" and p not in json_paths:
                json_paths.append(p)
            elif suffix == ".xml" and p not in xml_paths:
                xml_paths.append(p)
            elif suffix in (".md", ".txt") and p not in text_paths:
                text_paths.append(p)
            elif suffix == ".pdf" and p not in pdf_paths:
                pdf_paths.append(p)
        if include_extra_formats:
            has_primary_structured = bool(json_paths or manifest_file_map)
            for rp, is_paper_subdir in _iter_scan_files(input_dir, max_depth=3):
                low = rp.name.lower()
                suf = rp.suffix.lower()
                if suf in (".json", ".jsonl"):
                    if low in CONTROL_JSON_NAMES or rp in json_paths:
                        continue
                    try:
                        probe = _load_jsonl_as_paper(rp) if suf == ".jsonl" else load_json(rp)
                        looks_like_paper = _looks_like_paper_json(probe)
                    except Exception:
                        looks_like_paper = is_paper_subdir
                    if looks_like_paper:
                        json_paths.append(rp)
                elif suf == ".xml" and rp not in xml_paths:
                    xml_paths.append(rp)
                elif suf == ".pdf" and rp not in pdf_paths:
                    pdf_paths.append(rp)
                elif suf in (".md", ".txt"):
                    if low in CONTROL_TEXT_NAMES or rp in text_paths:
                        continue
                    if is_paper_subdir or (not has_primary_structured and not json_paths and not pdf_paths):
                        text_paths.append(rp)

    if not (json_paths or xml_paths or text_paths or pdf_paths):
        errors.append("No primary-material.json, secondary-material.json, material.json, or other readable paper materials found")

    paragraphs = []
    document_metadata = []
    seen_materials = set()
    indexed_source_formats = {}
    derived_doi_to_source = {}
    derived_meta = {}

    # 1. Process JSON materials first (highest priority, JATS-anchored)
    for path in json_paths:
        key = str(path.resolve())
        if key in seen_materials:
            continue
        seen_materials.add(key)
        if not path.exists():
            errors.append(f"Material does not exist: {path}")
            missing_materials.append({"source_id": manifest_file_map.get(key), "expected_path": str(path), "reason": "File does not exist"})
            continue
        try:
            data = _load_jsonl_as_paper(path) if path.suffix.lower() == ".jsonl" else load_json(path)
            metadata = top_level_metadata(data)
            default_source = record_source_id(metadata) or manifest_file_map.get(key)
            doi = canonical_doi(record_doi(metadata))
            if not default_source and doi:
                default_source = by_doi.get(doi)
            if not default_source and not doi and not manifest_records and path.name.lower() != "material.json":
                if not (isinstance(data, dict) and any(k in data for k in ("documents", "papers"))):
                    default_source = path.stem
            extracted, skipped = extract_paragraphs(data, default_source, by_doi, derived_doi_to_source, derived_meta)
            has_unindexed_text = any("no explicit paragraph_id" in s.get("reason", "") for s in skipped)
            fb_source = default_source or (derived_doi_to_source.get(doi) if doi else None)
            if (not extracted or has_unindexed_text) and fb_source and isinstance(data, dict) and not any(
                "doi" in s.get("reason", "").lower() for s in skipped
            ):
                fallback = _fallback_extract_sections(data, fb_source)
                if fallback:
                    existing_texts = {r["text"] for r in extracted}
                    existing_pids = {r["paragraph_id"] for r in extracted}
                    for fb in fallback:
                        if fb["text"] not in existing_texts:
                            while fb["paragraph_id"] in existing_pids:
                                fb["paragraph_id"] += "-fb"
                            extracted.append(fb)
                            existing_texts.add(fb["text"])
                            existing_pids.add(fb["paragraph_id"])
                    skipped = [s for s in skipped if "no explicit paragraph_id" not in s.get("reason", "")]
            for record in extracted:
                record["material_path"] = str(path)
                indexed_source_formats[record["source_id"]] = "json"
            for record in skipped:
                record["material_path"] = str(path)
                warnings.append(f"{path}: {record['reason']} at {record['json_path']}")
            paragraphs.extend(extracted)
            document_metadata.append(
                {
                    "material_path": str(path),
                    "format": "json",
                    "sha256": file_sha256(path),
                    "metadata": metadata,
                    "paragraph_records": len(extracted),
                }
            )
        except Exception as exc:
            parse_failures.append({"path": str(path), "format": "json", "reason": str(exc)})
            errors.append(f"Cannot parse {path}: {exc}")

    already_indexed_sources = {r["source_id"] for r in paragraphs}
    already_indexed_dois = {
        canonical_doi(record_doi(doc["metadata"]))
        for doc in document_metadata
        if record_doi(doc["metadata"])
    }
    for sid in already_indexed_sources:
        m_doi = canonical_doi(record_doi(by_source.get(sid, {})))
        if m_doi:
            already_indexed_dois.add(m_doi)
    already_indexed_dois.update(derived_doi_to_source.keys())

    # 2. Process JATS XML materials (supplementary if already covered by JSON; primary otherwise)
    for path in xml_paths:
        key = str(path.resolve())
        if key in seen_materials:
            continue
        seen_materials.add(key)
        if not path.exists():
            errors.append(f"Material does not exist: {path}")
            continue
        try:
            fallback_sid = manifest_file_map.get(key)
            meta, xml_records = parse_jats_xml(path, fallback_sid, by_doi)
            xml_doi = canonical_doi(meta.get("doi"))
            xml_sid = meta.get("source_id")
            is_supplementary = (
                bool(already_indexed_sources)
                and (
                    (xml_doi and xml_doi in already_indexed_dois)
                    or (xml_sid and xml_sid in already_indexed_sources)
                    or ("publisher" in path.name.lower() and not explicit_materials)
                )
            )
            if is_supplementary:
                supplementary_xml.append(
                    {
                        "material_path": str(path),
                        "sha256": file_sha256(path),
                        "metadata": meta,
                        "paragraph_records": len(xml_records),
                        "table_records": sum(1 for r in xml_records if r.get("locator_type") == "table"),
                        "figure_records": sum(1 for r in xml_records if r.get("locator_type") == "figure"),
                        "note": "Indexed as supplementary XML cross-check (tables/figures/formulas) without duplicating primary JSON source.",
                    }
                )
                # Still add XML tables/figures if their IDs are not already in JSON paragraphs
                existing_pairs = {(r["source_id"], r["paragraph_id"]) for r in paragraphs}
                for rec in xml_records:
                    if rec.get("locator_type") in ("table", "figure"):
                        if (rec["source_id"], rec["paragraph_id"]) not in existing_pairs and rec["source_id"] in already_indexed_sources:
                            paragraphs.append(rec)
                            existing_pairs.add((rec["source_id"], rec["paragraph_id"]))
            else:
                for rec in xml_records:
                    indexed_source_formats[rec["source_id"]] = "jats_xml"
                paragraphs.extend(xml_records)
                already_indexed_sources.add(xml_sid)
                if xml_doi:
                    already_indexed_dois.add(xml_doi)
                document_metadata.append(
                    {
                        "material_path": str(path),
                        "format": "jats_xml",
                        "sha256": file_sha256(path),
                        "metadata": meta,
                        "paragraph_records": len(xml_records),
                    }
                )
        except Exception as exc:
            parse_failures.append({"path": str(path), "format": "jats_xml", "reason": str(exc)})
            warnings.append(f"Cannot parse XML {path}: {exc}")

    # 3. Process Markdown / Text materials
    for path in text_paths:
        key = str(path.resolve())
        if key in seen_materials:
            continue
        seen_materials.add(key)
        if not path.exists():
            errors.append(f"Material does not exist: {path}")
            continue
        try:
            sid = manifest_file_map.get(key) or path.stem
            if sid in already_indexed_sources and not explicit_materials:
                continue
            meta, txt_records = parse_markdown_or_text(path, sid)
            fmt = "markdown" if path.suffix.lower() == ".md" else "text"
            for rec in txt_records:
                indexed_source_formats[rec["source_id"]] = fmt
            paragraphs.extend(txt_records)
            already_indexed_sources.add(sid)
            document_metadata.append(
                {
                    "material_path": str(path),
                    "format": fmt,
                    "sha256": file_sha256(path),
                    "metadata": meta,
                    "paragraph_records": len(txt_records),
                }
            )
        except Exception as exc:
            parse_failures.append({"path": str(path), "format": "text", "reason": str(exc)})
            warnings.append(f"Cannot parse text file {path}: {exc}")

    # 4. Process PDF materials with graceful parse_failure recording
    for path in pdf_paths:
        key = str(path.resolve())
        if key in seen_materials:
            continue
        seen_materials.add(key)
        if not path.exists():
            errors.append(f"Material does not exist: {path}")
            continue
        sid = manifest_file_map.get(key) or path.stem
        if sid in already_indexed_sources and not explicit_materials:
            continue
        try:
            meta, pdf_records = parse_pdf(path, sid)
            pdf_doi = canonical_doi(meta.get("doi"))
            if pdf_doi and pdf_doi in already_indexed_dois and not explicit_materials:
                continue
            for rec in pdf_records:
                indexed_source_formats[rec["source_id"]] = "pdf"
            paragraphs.extend(pdf_records)
            already_indexed_sources.add(sid)
            if pdf_doi:
                already_indexed_dois.add(pdf_doi)
            document_metadata.append(
                {
                    "material_path": str(path),
                    "format": "pdf",
                    "sha256": file_sha256(path),
                    "metadata": meta,
                    "paragraph_records": len(pdf_records),
                }
            )
        except Exception as exc:
            parse_failures.append(
                {
                    "source_id": sid,
                    "path": str(path),
                    "format": "pdf",
                    "reason": str(exc),
                    "manual_takeover_hint": "Provide OCR/text-extracted JSON or Markdown for this PDF, or proceed in partial mode with parse_failure recorded.",
                }
            )
            warnings.append(f"PDF parse_failure for {path}: {exc}")

    # Collapse identical text serializations regardless of section differences.
    # Preserve every genuinely conflicting text variant so both remain inspectable and quotable.
    variants = {}
    pair_keys = {}
    for record in paragraphs:
        pair = (record["source_id"], record["paragraph_id"])
        key = (pair[0], pair[1], record["text"])
        pair_keys.setdefault(pair, set()).add(key)
        if key not in variants:
            variants[key] = dict(record)
            variants[key]["occurrences"] = []
        else:
            for opt_field in ("section", "locator_type", "page", "table_or_figure"):
                if not variants[key].get(opt_field) and record.get(opt_field):
                    variants[key][opt_field] = record[opt_field]
        variants[key]["occurrences"].append(
            {"material_path": record["material_path"], "json_path": record["json_path"]}
        )

    duplicate_conflicts = []
    for pair, keys in sorted(pair_keys.items()):
        if len(keys) <= 1:
            continue
        variant_records = [variants[key] for key in sorted(keys, key=lambda k: k[2])]
        duplicate_conflicts.append(
            {
                "source_id": pair[0],
                "paragraph_id": pair[1],
                "material_path": variant_records[0]["material_path"],
                "variants": [
                    {
                        "text": item["text"],
                        "section": item.get("section"),
                        "occurrences": item["occurrences"],
                    }
                    for item in variant_records
                ],
            }
        )
    if duplicate_conflicts:
        warnings.append(f"{len(duplicate_conflicts)} paragraph identifiers have conflicting text variants")

    paragraph_list = sorted(
        variants.values(),
        key=lambda item: (item["source_id"], item["paragraph_id"], item["text"], item["json_path"]),
    )
    source_ids = sorted({record["source_id"] for record in paragraph_list})
    sources = []
    for source_id in source_ids:
        own_paragraphs = [p for p in paragraph_list if p["source_id"] == source_id]
        manifest_record = by_source.get(source_id, {})
        if not manifest_record:
            for record in manifest_records:
                if record_source_id(record) == source_id:
                    manifest_record = record
                    break
        metadata = {}
        for document in document_metadata:
            candidate = document["metadata"]
            if record_source_id(candidate) == source_id:
                metadata = candidate
                break
        combined = dict(manifest_record)
        if source_id in derived_meta:
            combined.update(derived_meta[source_id])
        combined.update(metadata)
        doi = record_doi(combined)
        if not doi:
            for doc in document_metadata:
                candidate_doi = record_doi(doc["metadata"])
                if candidate_doi and record_source_id(doc["metadata"]) == source_id:
                    doi = candidate_doi
                    break
        title = scalar_string(combined.get("title")) or "Title not supplied in parsed metadata"
        # Prefer primary document_metadata entry over supplementary XML or aggregate fallback
        doc_by_path = {doc["material_path"]: doc for doc in document_metadata}
        primary_paths = [
            p["material_path"]
            for p in own_paragraphs
            if p["material_path"] in doc_by_path
        ]
        # Prefer dedicated source file over aggregate material.json when both exist
        dedicated_paths = [
            mp for mp in primary_paths if Path(mp).name.lower() != "material.json"
        ]
        material_path = (dedicated_paths or primary_paths or [own_paragraphs[0]["material_path"]])[0]
        sha256 = doc_by_path[material_path]["sha256"] if material_path in doc_by_path else None
        sources.append(
            {
                "source_id": source_id,
                "doi": doi,
                "title": title,
                "authors": author_names(combined.get("authors")),
                "material_path": material_path,
                "sha256": sha256,
                "license": combined.get("license") or combined.get("licence"),
                "format": indexed_source_formats.get(source_id, "json"),
                "paragraph_count": len({item["paragraph_id"] for item in own_paragraphs}),
            }
        )

    # Detect manifest-registered sources that yielded zero indexed paragraphs
    for m_sid in sorted(set(by_source) - set(source_ids)):
        if not any(item.get("source_id") == m_sid for item in missing_materials) and not any(
            item.get("source_id") == m_sid for item in parse_failures
        ):
            missing_materials.append(
                {
                    "source_id": m_sid,
                    "expected_path": None,
                    "referenced_in": str(manifest_path),
                    "reason": f"Manifest source {m_sid} produced zero indexed paragraphs in supplied materials",
                }
            )
            warnings.append(f"Manifest source {m_sid} has no indexed paragraphs in supplied materials")

    if not paragraph_list:
        errors.append("No paragraphs with both source_id and paragraph_id were extracted")
    if len(source_ids) < 2:
        warnings.append(
            "Fewer than two source IDs were indexed; verify material availability before claiming a cross-paper graph"
        )
    return {
        "index_version": "1.1",
        "input_dir": str(input_dir),
        "sources": sources,
        "paragraphs": paragraph_list,
        "document_metadata": document_metadata,
        "supplementary_xml": supplementary_xml,
        "duplicate_conflicts": duplicate_conflicts,
        "missing_materials": missing_materials,
        "parse_failures": parse_failures,
        "warnings": warnings,
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", help="Input directory")
    parser.add_argument("--material", action="append", help="Explicit material file (JSON/XML/MD/TXT/PDF); repeatable")
    parser.add_argument("--output", required=True, help="Output material-index.json")
    args = parser.parse_args()
    index = build_index(Path(args.input), args.material)
    dump_json(Path(args.output), index)
    print(
        json.dumps(
            {
                "output": str(Path(args.output).resolve()),
                "sources": len(index["sources"]),
                "paragraphs": len(index["paragraphs"]),
                "missing_materials": len(index["missing_materials"]),
                "parse_failures": len(index["parse_failures"]),
                "warnings": len(index["warnings"]),
                "errors": index["errors"],
            },
            ensure_ascii=False,
        )
    )
    return 2 if index["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
