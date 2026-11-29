#!/usr/bin/env python3
"""Index paragraph-level evidence from the supplied paper JSON files.

Only explicit source and paragraph identifiers are accepted. The script never
assigns root case metadata to a secondary paper and never invents PDF pages.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

DEFAULT_MATERIALS = (
    "primary-material.json",
    "secondary-material.json",
    "material.json",
)
TEXT_KEYS = ("text", "paragraph_text", "content", "body", "value")
PARAGRAPH_KEYS = ("paragraph_id", "para_id", "pid")
SOURCE_KEYS = ("source_id", "paper_id", "document_id")
SECTION_KEYS = ("section", "section_title", "section_name")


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
        return str(value)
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
                given = item.get("given") or item.get("given_name") or ""
                family = item.get("family") or item.get("family_name") or ""
                name = normalize_space(f"{given} {family}")
            if name:
                names.append(str(name))
    return names


def metadata_records(value, path="$"):
    """Yield only records that carry their own document-level identifier."""
    if isinstance(value, dict):
        if any(key in value for key in SOURCE_KEYS) and any(
            key in value for key in ("doi", "DOI", "title")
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
    for key in ("source_id", "paper_id", "document_id", "doi", "DOI", "title"):
        value = scalar_string(data.get(key))
        if value:
            result[key] = value
    authors = author_names(data.get("authors"))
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


def extract_paragraphs(data, default_source=None, doi_to_source=None):
    records = []
    skipped = []
    doi_to_source = doi_to_source or {}
    source_to_doi = {source: doi for doi, source in doi_to_source.items()}

    def walk(value, source_id, section, json_path):
        if isinstance(value, dict):
            local_source = source_id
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
                        return
                    else:
                        local_source = mapped_source
                elif explicit_source:
                    indexed_doi = source_to_doi.get(explicit_source)
                    if indexed_doi and own_doi != indexed_doi:
                        skipped.append({"json_path": json_path,
                                        "reason": f"source_id {explicit_source} has registered DOI {indexed_doi}, not {own_doi}"})
                        return
                    else:
                        local_source = explicit_source
                else:
                    skipped.append(
                        {"json_path": json_path, "reason": f"document DOI {own_doi} has no manifest source_id; parent source not inherited"}
                    )
                    local_source = None
            elif explicit_source:
                local_source = explicit_source
            local_section = section
            for key in SECTION_KEYS:
                candidate = scalar_string(value.get(key))
                if candidate:
                    local_section = candidate
                    break
            text, text_key = text_from_record(value)
            paragraph_id, id_key = paragraph_id_from_record(value, text is not None)
            if text is not None and paragraph_id:
                if local_source:
                    records.append(
                        {
                            "source_id": local_source,
                            "paragraph_id": paragraph_id,
                            "section": local_section,
                            "text": text,
                            "json_path": json_path,
                            "id_field": id_key,
                            "text_field": text_key,
                        }
                    )
                else:
                    skipped.append(
                        {"json_path": json_path, "reason": "paragraph has no explicit source_id"}
                    )
            elif text is not None and text_key in ("text", "paragraph_text"):
                skipped.append(
                    {"json_path": json_path, "reason": "text record has no explicit paragraph_id"}
                )
            for key, child in value.items():
                if key in TEXT_KEYS and isinstance(child, (str, list)):
                    continue
                walk(child, local_source, local_section, f"{json_path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, source_id, section, f"{json_path}[{index}]")

    walk(data, default_source, None, "$")
    return records, skipped


def build_index(input_dir, explicit_materials):
    input_dir = input_dir.resolve()
    manifest_path = input_dir / "corpus-manifest.json"
    manifest_records = []
    errors = []
    warnings = []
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
            # Only source-bearing paper records may resolve DOIs. A source-less
            # manifest root must not overwrite the explicit paper mapping.
            if doi:
                by_doi[doi] = source_id

    material_paths = []
    if explicit_materials:
        material_paths = [Path(item).resolve() for item in explicit_materials]
    else:
        material_paths = [input_dir / name for name in DEFAULT_MATERIALS]
        material_paths = [path for path in material_paths if path.exists()]
    if not material_paths:
        errors.append("No primary-material.json, secondary-material.json, or material.json found")

    paragraphs = []
    document_metadata = []
    seen_materials = set()
    for path in material_paths:
        key = str(path.resolve())
        if key in seen_materials:
            continue
        seen_materials.add(key)
        if not path.exists():
            errors.append(f"Material does not exist: {path}")
            continue
        try:
            data = load_json(path)
            metadata = top_level_metadata(data)
            default_source = record_source_id(metadata)
            doi = canonical_doi(record_doi(metadata))
            if not default_source and doi:
                default_source = by_doi.get(doi)
            extracted, skipped = extract_paragraphs(data, default_source, by_doi)
            for record in extracted:
                record["material_path"] = str(path)
            for record in skipped:
                record["material_path"] = str(path)
                warnings.append(f"{path}: {record['reason']} at {record['json_path']}")
            paragraphs.extend(extracted)
            document_metadata.append(
                {
                    "material_path": str(path),
                    "sha256": file_sha256(path),
                    "metadata": metadata,
                    "paragraph_records": len(extracted),
                }
            )
        except Exception as exc:
            errors.append(f"Cannot parse {path}: {exc}")

    # Collapse only identical serializations. Preserve every conflicting text
    # variant so either supplied version remains inspectable and quotable.
    variants = {}
    pair_keys = {}
    for record in paragraphs:
        pair = (record["source_id"], record["paragraph_id"])
        fingerprint = (record["text"], record.get("section"))
        key = (pair[0], pair[1], fingerprint[0], fingerprint[1])
        pair_keys.setdefault(pair, set()).add(key)
        if key not in variants:
            variants[key] = dict(record)
            variants[key]["occurrences"] = []
        variants[key]["occurrences"].append(
            {"material_path": record["material_path"], "json_path": record["json_path"]}
        )
    duplicate_conflicts = []
    for pair, keys in sorted(pair_keys.items()):
        if len(keys) <= 1:
            continue
        variant_records = [variants[key] for key in sorted(keys, key=lambda k: (k[2], k[3] or ""))]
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
        warnings.append(
            f"{len(duplicate_conflicts)} paragraph identifiers have conflicting text variants"
        )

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
        combined.update(metadata)
        doi = record_doi(combined)
        if not doi:
            for doc in document_metadata:
                candidate_doi = record_doi(doc["metadata"])
                if candidate_doi and record_source_id(doc["metadata"]) == source_id:
                    doi = candidate_doi
                    break
        title = scalar_string(combined.get("title")) or "Title not supplied in parsed metadata"
        material_path = own_paragraphs[0]["material_path"]
        sha256 = None
        for doc in document_metadata:
            if doc["material_path"] == material_path:
                sha256 = doc["sha256"]
                break
        sources.append(
            {
                "source_id": source_id,
                "doi": doi,
                "title": title,
                "authors": author_names(combined.get("authors")),
                "material_path": material_path,
                "sha256": sha256,
                "license": combined.get("license") or combined.get("licence"),
                "paragraph_count": len({item["paragraph_id"] for item in own_paragraphs}),
            }
        )

    if not paragraph_list:
        errors.append("No paragraphs with both source_id and paragraph_id were extracted")
    if len(source_ids) < 2:
        warnings.append(
            "Fewer than two source IDs were indexed; verify material availability before claiming a cross-paper graph"
        )
    return {
        "index_version": "1.0",
        "input_dir": str(input_dir),
        "sources": sources,
        "paragraphs": paragraph_list,
        "document_metadata": document_metadata,
        "duplicate_conflicts": duplicate_conflicts,
        "warnings": warnings,
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", help="Input directory")
    parser.add_argument("--material", action="append", help="Explicit material JSON; repeatable")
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
                "warnings": len(index["warnings"]),
                "errors": index["errors"],
            },
            ensure_ascii=False,
        )
    )
    return 2 if index["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
