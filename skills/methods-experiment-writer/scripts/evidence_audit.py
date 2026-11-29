#!/usr/bin/env python3
"""Initialize and audit evidence-grounded Methods/Experiments deliverables.

Python 3.8+; standard library only. Paths are explicit so the script is portable
across the challenge runtime and ordinary local use.
"""

import argparse
import contextlib
import csv
import decimal
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile
from xml.etree import ElementTree

STATUS_VALUES = {"supported", "inferred", "conflict", "missing", "not_applicable"}
TEXT_SUFFIXES = {
    ".txt", ".md", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".xml",
    ".csv", ".tsv", ".py", ".r", ".sh", ".ps1", ".tex", ".cfg", ".ini",
    ".log", ".c", ".cc", ".cpp", ".h", ".hpp", ".java", ".js", ".ts",
}
# Accept compact quantities (8ms) while keeping identifiers such as model16 and 8msGPU out.
ATTACHED_UNIT = r"(?:ns|[µμu]s|ms|s|min|h|nm|[µμu]m|mm|cm|km|m|[µμu]g|mg|kg|g|mL|[µμu]L|L|Hz|kHz|MHz|GHz|kPa|MPa|Pa|mV|V|mW|W|K|rpm)"
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])[-+−]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+−]?\d+)?"
    r"(?=(?:" + ATTACHED_UNIT + r")?(?![A-Za-z0-9_]|\.\d))"
)
MARKER_RE = re.compile(
    r"\[(?:作者确认|Author confirmation)\s*[:：][^\]]+\]|\b(?:TBD|TODO)\b|待确认|待定",
    re.IGNORECASE,
)
PATH_KEY_RE = re.compile(
    r"(?:path|file|artifact|manuscript|chapter|preview|output|document|ledger|report)",
    re.IGNORECASE,
)
PROVENANCE_ALIASES = {
    "status": {"status", "run_status", "state"},
    "sources": {"sources", "source_records", "evidence"},
    "uncertainty": {"uncertainty", "uncertainties", "gaps", "limitations"},
    "change_records": {"change_records", "changes", "change_record", "revision_records"},
}
COVERAGE_ELEMENTS = (
    "Method steps",
    "Experimental settings",
    "Parameters",
    "Data and splits",
    "Controls and comparisons",
    "Reproducibility and limitations",
)
COVERAGE_STATUSES = {"covered", "partial", "missing", "not_applicable"}
PARAMETER_COLUMNS = {
    "name", "value", "unit", "object", "stage", "scope", "evidence_id",
    "status", "draft_locator", "source_path", "source_locator", "notes",
}


def read_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path, data, overwrite=True):
    target = Path(path)
    if target.exists() and not overwrite:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(str(tmp), str(target))
    return True


def case_identifier(case):
    if not isinstance(case, dict):
        return None
    for key in ("case_id", "id"):
        value = case.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            return value
    return None


def names_from_list(value):
    names = []
    if not isinstance(value, list):
        return names
    for item in value:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            for key in ("name", "key", "id", "path"):
                if isinstance(item.get(key), str):
                    names.append(item[key])
                    break
    return names


def contract_fields(case):
    """Extract common output-contract shapes without claiming a universal schema."""
    if not isinstance(case, dict):
        return []
    contract = case.get("output_contract")
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        contract = contract["schema"]
    if isinstance(contract, list):
        return list(dict.fromkeys(names_from_list(contract)))
    if not isinstance(contract, dict):
        return []

    for key in ("fields", "artifacts", "outputs"):
        value = contract.get(key)
        if isinstance(value, dict):
            return list(value.keys())
        listed = names_from_list(value)
        if listed:
            return list(dict.fromkeys(listed))

    properties = contract.get("properties")
    if isinstance(properties, dict):
        required = names_from_list(contract.get("required"))
        return list(dict.fromkeys(list(properties.keys()) + required))

    required = names_from_list(contract.get("required"))
    if required:
        return list(dict.fromkeys(required))

    ignored = {
        "description", "title", "type", "format", "version", "notes",
        "instructions", "schema", "$schema",
    }
    candidates = []
    for key, value in contract.items():
        if key in ignored:
            continue
        if isinstance(value, (str, dict, list)) or value is None:
            candidates.append(key)
    return candidates


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory_tree(root):
    root = Path(root).resolve()
    records = []
    if not root.exists():
        return records
    if root.is_file():
        candidates = [root]
    else:
        candidates = []
        for current, directories, files in os.walk(str(root), followlinks=False):
            directories[:] = sorted(d for d in directories if not Path(current, d).is_symlink())
            for filename in sorted(files):
                candidates.append(Path(current, filename))
    for path in candidates:
        try:
            if path.is_symlink():
                continue
            stat = path.stat()
            record = {
                "path": str(path.resolve()),
                "relative_path": str(path.relative_to(root)) if root.is_dir() else path.name,
                "size_bytes": stat.st_size,
                "sha256": file_digest(path) if stat.st_size <= 32 * 1024 * 1024 else None,
                "hash_status": "computed" if stat.st_size <= 32 * 1024 * 1024 else "skipped_file_over_32MiB",
            }
        except (OSError, ValueError) as exc:
            record = {"path": str(path), "error": str(exc)}
        records.append(record)
    return records


PARAM_HINT_RE = re.compile(
    r"(?:learning[_\s-]?rate|\blr\b|batch[_\s-]?size|epoch|seed|optimizer|weight[_\s-]?decay|"
    r"dropout|scheduler|warmup|split|train|val(?:idation)?|test|dataset|model|metric|"
    r"gpu|cuda|cpu|precision|fp16|bf16|steps|layers|hidden|dim|heads|temperature|top_?[pk]|"
    r"sample[_\s-]?size|replicates?|folds?|alpha|beta|version|python|pytorch|torch|tensorflow)",
    re.IGNORECASE,
)
KV_NUM_RE = re.compile(r"^\s*[\w.\-\"']+\s*[:=]\s*[^\s#].*\d")


def _silent_pdf_summary(pdf_path):
    """Extract compact page count and per-page head snippets without stdout pollution."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as _pdf_mod  # type: ignore
            except ImportError:
                import fitz as _pdf_mod  # type: ignore
        doc = _pdf_mod.open(str(pdf_path))
        try:
            pages = []
            total_chars = 0
            for idx in range(min(doc.page_count, 30)):
                txt = doc.load_page(idx).get_text("text") or ""
                total_chars += len(txt)
                first_lines = [ln.strip() for ln in txt.splitlines() if ln.strip()][:3]
                pages.append({"page": idx + 1, "chars": len(txt), "preview": " | ".join(first_lines)[:200]})
            return {"backend": "pymupdf", "page_count": int(doc.page_count), "sampled_chars": total_chars, "pages": pages}
        finally:
            doc.close()
    except Exception:
        pass
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, "-enc", "UTF-8", str(pdf_path), "-"], capture_output=True, timeout=30, check=False)
            if proc.returncode == 0:
                raw = proc.stdout.decode("utf-8", errors="replace")
                split_pages = raw.split("\f")
                if raw.endswith("\f") and split_pages:
                    split_pages.pop()
                pages = []
                for idx, txt in enumerate(split_pages[:30], 1):
                    first_lines = [ln.strip() for ln in txt.splitlines() if ln.strip()][:3]
                    pages.append({"page": idx, "chars": len(txt), "preview": " | ".join(first_lines)[:200]})
                return {"backend": "pdftotext", "page_count": len(split_pages), "sampled_chars": len(raw), "pages": pages}
        except Exception:
            pass
    return {"backend": "unavailable", "page_count": None, "note": "No PDF text backend available; use runtime PDF tools."}


def build_source_digest(inventory_records):
    """Pre-extract candidate experimental parameter lines and PDF page outlines for fast evidence discovery."""
    text_candidates = []
    pdf_summaries = []
    scanned_text_files = 0
    for rec in inventory_records:
        raw_path = rec.get("path")
        if not raw_path or "error" in rec:
            continue
        p = Path(raw_path)
        suffix = p.suffix.lower()
        rel = rec.get("relative_path", p.name)
        if suffix == ".pdf":
            if len(pdf_summaries) >= 8:
                continue
            info = _silent_pdf_summary(p)
            info["relative_path"] = rel
            pdf_summaries.append(info)
        elif suffix in TEXT_SUFFIXES and rec.get("size_bytes", 0) <= 2 * 1024 * 1024 and scanned_text_files < 40:
            scanned_text_files += 1
            hits = []
            try:
                lines = p.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            except OSError:
                continue
            for lineno, line in enumerate(lines, 1):
                stripped = line.strip()
                if not stripped or len(stripped) > 300:
                    continue
                if PARAM_HINT_RE.search(stripped) or KV_NUM_RE.search(stripped):
                    hits.append({"line": lineno, "text": stripped[:220]})
                    if len(hits) >= 40:
                        break
            if hits:
                text_candidates.append({"relative_path": rel, "line_count": len(lines), "candidate_lines": hits})
    return {
        "schema_version": "1.0",
        "note": "Automated candidate pre-scan only; verify every parameter and scope against the full source file before citing.",
        "scanned_text_files": scanned_text_files,
        "omitted_pdf_count": max(0, sum(str(rec.get("relative_path", "")).lower().endswith(".pdf")
                                       for rec in inventory_records) - len(pdf_summaries)),
        "text_parameter_candidates": text_candidates,
        "pdf_summaries": pdf_summaries,
    }


def command_init(args):
    case = read_json(args.case)
    case_id = case_identifier(case)
    fields = contract_fields(case)
    output_dir = Path(args.output_dir)
    work_dir = Path(args.work_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    result = {"case_id": case_id}
    for field in fields:
        if field != "case_id":
            result[field] = None
    for field in ("status", "sources", "uncertainty", "change_records"):
        result.setdefault(field, None if field == "status" else [])
    metadata = dict(result)
    contract = case.get("output_contract", {})
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        contract = contract["schema"]
    closed_contract = isinstance(contract, dict) and contract.get("additionalProperties") is False
    if closed_contract:
        result = {key: value for key, value in result.items() if key in contract.get("properties", {})}

    ledger = {"schema_version": "1.0", "case_id": case_id, "entries": []}
    created = []
    preserved = []
    for path, data in (
        (output_dir / "result.json", result),
        (output_dir / "evidence_ledger.json", ledger),
    ):
        if write_json(path, data, overwrite=False):
            created.append(str(path))
        else:
            preserved.append(str(path))
    if closed_contract:
        metadata_path = output_dir / "run_metadata.json"
        if write_json(metadata_path, metadata, overwrite=False):
            created.append(str(metadata_path))
        else:
            preserved.append(str(metadata_path))

    inventory_path = work_dir / "source_inventory.json"
    inv_files = inventory_tree(args.input_root)
    inventory = {
        "case_id": case_id,
        "input_root": str(Path(args.input_root).resolve()),
        "files": inv_files,
    }
    write_json(inventory_path, inventory)
    created.append(str(inventory_path))

    digest_path = work_dir / "source_digest.json"
    digest = build_source_digest(inv_files)
    digest["case_id"] = case_id
    write_json(digest_path, digest)
    created.append(str(digest_path))

    query_path = output_dir / "author_queries.md"
    if not query_path.exists():
        query_path.write_text(
            "# Author queries\n\nNo queries recorded yet. Replace this line during evidence review; "
            "if none are needed, state that the supplied evidence raised no unresolved author queries.\n",
            encoding="utf-8",
        )
        created.append(str(query_path))
    else:
        preserved.append(str(query_path))

    asset_dir = Path(__file__).resolve().parents[1] / "assets"
    for asset_name in ("coverage_matrix.md", "parameter_table.csv"):
        target = output_dir / asset_name
        if target.exists():
            preserved.append(str(target))
        else:
            shutil.copyfile(str(asset_dir / asset_name), str(target))
            created.append(str(target))

    print(json.dumps({
        "case_id": case_id,
        "contract_fields": fields,
        "created": created,
        "preserved": preserved,
        "digest_summary": {
            "text_files_with_candidates": len(digest["text_parameter_candidates"]),
            "pdf_count": len(digest["pdf_summaries"]),
        },
    }, ensure_ascii=False, indent=2))
    if case_id is None:
        print("WARNING: case_id was not found; populate it from the actual case before submission.", file=sys.stderr)
    if not fields:
        print("WARNING: output_contract fields were not recognized; inspect and populate them manually.", file=sys.stderr)
    return 0


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def add(self, severity, code, message, location=None):
        item = {"code": code, "message": message}
        if location:
            item["location"] = str(location)
        getattr(self, severity).append(item)

    def error(self, code, message, location=None):
        self.add("errors", code, message, location)

    def warning(self, code, message, location=None):
        self.add("warnings", code, message, location)


def normalize_text(value):
    return re.sub(r"\s+", " ", value).strip()


def check_schema(value, schema, report, location):
    """Validate the bundled schema and common contract constraints without dependencies.

    This is deliberately a subset, not a replacement for a JSON Schema engine.
    Unsupported constraints are disclosed rather than silently certified.
    """
    if schema is True:
        return
    if schema is False:
        report.error("schema_forbidden", "Value is forbidden by schema.", location)
        return
    if not isinstance(schema, dict):
        return
    supported = {"type", "required", "properties", "additionalProperties", "items",
                 "enum", "const", "pattern", "minLength", "minItems", "allOf", "if", "then",
                 "$schema", "$id", "title", "description", "default", "examples"}
    for key in sorted(set(schema) - supported):
        report.warning("schema_constraint_not_checked", "Manually validate schema keyword: %s" % key, location)
    types = {
        "null": value is None, "boolean": isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "string": isinstance(value, str), "array": isinstance(value, list),
        "object": isinstance(value, dict),
    }
    expected = schema.get("type")
    if expected is not None:
        allowed = expected if isinstance(expected, list) else [expected]
        if not any(types.get(t, False) for t in allowed):
            report.error("schema_type_mismatch", "Expected type %r." % expected, location)
            return
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        report.error("schema_const_mismatch", "Value differs from required constant.", location)
    if "enum" in schema and not any(value == item and type(value) is type(item) for item in schema["enum"]):
        report.error("schema_enum_mismatch", "Value is not in the allowed enum.", location)
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            report.error("schema_string_short", "String is shorter than minLength.", location)
        if "pattern" in schema and not re.search(schema["pattern"], value):
            report.error("schema_pattern_mismatch", "String does not match schema pattern.", location)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                report.error("schema_required_missing", "Required key is missing: %s" % key, location)
        properties = schema.get("properties", {})
        for key, child in value.items():
            if key in properties:
                check_schema(child, properties[key], report, "%s.%s" % (location, key))
            elif "additionalProperties" in schema:
                check_schema(child, schema["additionalProperties"], report, "%s.%s" % (location, key))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            report.error("schema_array_short", "Array is shorter than minItems.", location)
        if "items" in schema:
            for index, child in enumerate(value):
                check_schema(child, schema["items"], report, "%s[%d]" % (location, index))
    for child_schema in schema.get("allOf", []):
        check_schema(value, child_schema, report, location)
    if "if" in schema:
        probe = Report()
        check_schema(value, schema["if"], probe, location)
        if not probe.errors:
            check_schema(value, schema.get("then", True), report, location)


def resolve_source(path_value, input_root, output_dir, case_path):
    candidate = Path(path_value)
    if candidate.is_absolute():
        return candidate
    roots = [Path(input_root), Path(output_dir), Path(case_path).resolve().parent]
    for root in roots:
        resolved = root / candidate
        if resolved.exists():
            return resolved
    return roots[0] / candidate


def check_source(source, location, input_root, output_dir, case_path, report, stats):
    if not isinstance(source, dict):
        report.error("invalid_source", "Source must be an object.", location)
        return
    path_value = source.get("path")
    locator = source.get("locator")
    if not isinstance(path_value, str) or not path_value.strip():
        report.error("source_path_missing", "A non-empty source path is required.", location)
        return
    if not isinstance(locator, str) or not locator.strip():
        report.error("source_locator_missing", "A precise source locator is required.", location)
    source_path = resolve_source(path_value, input_root, output_dir, case_path)
    if not source_path.is_file():
        report.error("source_not_found", "Source file does not exist: %s" % source_path, location)
        return

    quote = source.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        report.warning("quote_absent", "No verbatim quote was supplied; verify the locator manually.", location)
        return
    if source_path.suffix.lower() not in TEXT_SUFFIXES:
        stats["quotes_not_checked"] += 1
        report.warning("quote_not_checked", "Binary source requires manual quote and locator verification.", location)
        return
    try:
        if source_path.stat().st_size > 32 * 1024 * 1024:
            report.warning("quote_not_checked", "Text source exceeds 32 MiB; verify its quote manually.", location)
            return
        content = source_path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        report.error("source_unreadable", str(exc), location)
        return
    if normalize_text(quote) not in normalize_text(content):
        report.error("quote_not_found", "Quoted evidence was not found in the indicated text source.", location)
    else:
        stats["quotes_checked"] += 1
        # Canonical line locators are checked against the selected excerpt,
        # not merely against some other occurrence in the same file.
        match = re.fullmatch(r"(?:line|lines|L)\s*(\d+)(?:\s*[-–:]\s*(\d+))?(?:\s*;.*)?", str(locator), re.IGNORECASE)
        if match:
            start = int(match.group(1))
            end = int(match.group(2) or start)
            lines = content.splitlines()
            if start < 1 or end < start or end > len(lines):
                report.error("source_line_range_invalid", "Line locator lies outside the source.", location)
            elif normalize_text(quote) not in normalize_text("\n".join(lines[start - 1:end])):
                report.error("quote_locator_mismatch", "Quote exists in file but not at the stated lines.", location)


def contains_key(value, key):
    if isinstance(value, dict):
        if key in value:
            return True
        return any(contains_key(child, key) for child in value.values())
    if isinstance(value, list):
        return any(contains_key(child, key) for child in value)
    return False


def alias_values(value, aliases):
    if isinstance(value, dict):
        found = [child for key, child in value.items() if key in aliases]
        for key, child in value.items():
            if key not in aliases:
                found.extend(alias_values(child, aliases))
        return found
    if isinstance(value, list):
        return [item for child in value for item in alias_values(child, aliases)]
    return []


def empty_value(value):
    return value is None or (isinstance(value, str) and not value.strip())


def check_ledger(ledger, input_root, output_dir, case_path, report, stats):
    schema_path = Path(__file__).resolve().parents[1] / "assets" / "evidence_ledger.schema.json"
    check_schema(ledger, read_json(schema_path), report, "ledger")
    if not isinstance(ledger, dict) or not isinstance(ledger.get("entries"), list):
        report.error("invalid_ledger", "Evidence ledger must be an object with an entries array.", "evidence_ledger.json")
        return []
    entries = ledger["entries"]
    seen = set()
    for index, entry in enumerate(entries):
        location = "entries[%d]" % index
        if not isinstance(entry, dict):
            report.error("invalid_entry", "Evidence entry must be an object.", location)
            continue
        evidence_id = entry.get("id")
        if not isinstance(evidence_id, str) or not re.fullmatch(r"E[0-9]{3,}", evidence_id):
            report.error("invalid_evidence_id", "Evidence ID must match E followed by at least three digits.", location)
        elif evidence_id in seen:
            report.error("duplicate_evidence_id", "Duplicate evidence ID: %s" % evidence_id, location)
        else:
            seen.add(evidence_id)
            location = "%s (%s)" % (location, evidence_id)
        for key in ("kind", "claim", "status", "sources", "draft_locator"):
            if key not in entry:
                report.error("entry_field_missing", "Required evidence field is missing: %s" % key, location)
        if empty_value(entry.get("claim")):
            report.error("claim_missing", "Evidence claim must be non-empty.", location)
        status = entry.get("status")
        if not isinstance(status, str):
            report.error("invalid_status", "Evidence status must be a string.", location)
            continue
        if status not in STATUS_VALUES:
            report.error("invalid_status", "Unknown evidence status: %r" % status, location)
        sources = entry.get("sources")
        if not isinstance(sources, list):
            report.error("invalid_sources", "Evidence sources must be an array.", location)
            sources = []
        if status in {"supported", "inferred"} and not sources:
            report.error("support_missing", "Supported/inferred evidence requires at least one source.", location)
        if status == "inferred" and empty_value(entry.get("rationale")):
            report.error("rationale_missing", "Inferred evidence requires a rationale.", location)
        if status == "not_applicable" and empty_value(entry.get("rationale")):
            report.error("rationale_missing", "Not-applicable evidence requires a study-specific rationale.", location)
        if status == "conflict" and len(sources) < 2:
            report.error("conflict_sources_missing", "A conflict requires at least two source records.", location)
        if status in {"conflict", "missing"} and empty_value(entry.get("author_query")):
            report.error("author_query_missing", "Missing/conflicting evidence requires an author query.", location)
        if status in {"supported", "inferred"} and entry.get("draft_locator") is None:
            report.warning("draft_locator_absent", "Supported evidence has no draft locator; confirm that it is intentionally unused.", location)
        for source_index, source in enumerate(sources):
            check_source(
                source,
                "%s.sources[%d]" % (location, source_index),
                input_root,
                output_dir,
                case_path,
                report,
                stats,
            )
    if not entries:
        report.error("ledger_empty", "Evidence ledger contains no entries.", "evidence_ledger.json")
    # Continue auditing valid objects even if other entries are malformed.
    return [entry for entry in entries if isinstance(entry, dict)
            and isinstance(entry.get("id"), str) and isinstance(entry.get("status"), str)]


def looks_like_artifact(key, value):
    if not isinstance(value, str) or not value.strip() or "://" in value:
        return False
    suffix = Path(value).suffix.lower()
    if suffix not in TEXT_SUFFIXES | {".pdf", ".png", ".jpg", ".jpeg", ".docx", ".pptx", ".xlsx", ".html"}:
        return False
    return bool(PATH_KEY_RE.search(key) or "/" in value or "\\" in value or not re.search(r"\s", value))


def walk_artifacts(value, key="result", location="result"):
    found = []
    if isinstance(value, dict):
        for child_key, child in value.items():
            found.extend(walk_artifacts(child, str(child_key), "%s.%s" % (location, child_key)))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(walk_artifacts(child, key, "%s[%d]" % (location, index)))
    elif looks_like_artifact(key, value):
        found.append((location, value))
    return found


def numeric_tokens(value):
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float, decimal.Decimal)):
        value = str(value)
    if not isinstance(value, str):
        return set()
    tokens = set()
    for token in NUMBER_RE.findall(value):
        try:
            tokens.add(str(decimal.Decimal(token.replace("−", "-")).normalize()))
        except decimal.InvalidOperation:
            continue
    return tokens


def ledger_numbers(entries):
    numbers = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("status") in {"missing", "not_applicable"}:
            continue
        # Claim prose is not a substitute for a recorded value. Conflict
        # alternatives are deliberately excluded from approved numbers.
        if entry.get("status") == "conflict":
            continue
        for key in ("value",):
            value = entry.get(key)
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            numbers.update(numeric_tokens(value))
    return numbers


def chapter_lines(path):
    if path.suffix.lower() != ".docx":
        return path.read_text(encoding="utf-8-sig").splitlines(), "line"
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        with archive.open("word/document.xml") as stream:
            root = ElementTree.parse(stream).getroot()
    body = root.find(namespace + "body")
    if body is None:
        raise ValueError("DOCX has no WordprocessingML body")
    paragraphs = []
    for paragraph in body.iter(namespace + "p"):
        # Word can wrap a whole visible word or quantity across multiple runs.
        paragraphs.append("".join(
            (node.text or "") if node.tag == namespace + "t" else " "
            for node in paragraph.iter()
            if node.tag in {namespace + "t", namespace + "tab", namespace + "br"}
        ))
    return paragraphs, "paragraph"


def check_chapter(chapter_path, entries, report, stats):
    path = Path(chapter_path)
    try:
        if not path.is_file():
            report.error("chapter_not_found", "Main editable chapter does not exist: %s" % path, "chapter")
            return
        if path.stat().st_size == 0:
            report.error("chapter_empty", "Main editable chapter is empty.", str(path))
            return
    except OSError as exc:
        report.error("chapter_unreadable", str(exc), str(path))
        return
    if path.suffix.lower() not in TEXT_SUFFIXES | {".docx"}:
        stats["chapter_text_checked"] = False
        report.warning("chapter_text_not_checked", "Binary chapter requires manual content and preview inspection.", str(path))
        return
    try:
        lines, locator_kind = chapter_lines(path)
    except (OSError, ValueError, ElementTree.ParseError, zipfile.BadZipFile, KeyError) as exc:
        report.error("chapter_unreadable", str(exc), str(path))
        return
    if not any(line.strip() for line in lines):
        report.error("chapter_no_text", "Main chapter contains no auditable text.", str(path))
        return
    stats["chapter_text_checked"] = True
    stats["chapter_locator_unit"] = locator_kind
    markers = []
    unmatched = []
    supported_numbers = ledger_numbers(entries)
    scoped_numbers = {}
    for entry in entries:
        locator = entry.get("draft_locator")
        if not isinstance(locator, str):
            continue
        scope = re.fullmatch(locator_kind + r"s?\s+(\d+)(?:\s*[-–]\s*(\d+))?", locator.strip(), re.I)
        if not scope:
            continue
        start = int(scope.group(1))
        end = int(scope.group(2) or start)
        if not 1 <= start <= end <= len(lines):
            report.error("draft_line_range_invalid", "Manuscript locator is outside the audited chapter.", entry["id"])
            continue
        values = ledger_numbers([entry])
        for line_number in range(start, end + 1):
            scoped_numbers.setdefault(line_number, set()).update(values)
    stats["chapter_lines_scoped"] = len(scoped_numbers)
    scoped_mismatches = []
    for line_number, line in enumerate(lines, 1):
        for match in MARKER_RE.finditer(line):
            markers.append({locator_kind: line_number, "marker": match.group(0), "context": line.strip()[:240]})
        for match in NUMBER_RE.finditer(line):
            token = match.group(0)
            normalized = numeric_tokens(token)
            if not normalized:
                continue
            detail = {locator_kind: line_number, "value": token, "context": line.strip()[:240]}
            if not normalized.intersection(supported_numbers):
                unmatched.append(detail)
            elif line_number in scoped_numbers and not normalized.intersection(scoped_numbers[line_number]):
                scoped_mismatches.append(detail)
    stats["numbers_found_only_outside_linked_lines"] = len(scoped_mismatches)
    if scoped_mismatches:
        report.warning("number_scope_mismatch", json.dumps(scoped_mismatches[:100], ensure_ascii=False), str(path))
    stats["unresolved_markers"] = len(markers)
    stats["unmatched_numbers"] = len(unmatched)
    if markers:
        report.warning(
            "unresolved_markers",
            json.dumps(markers[:50], ensure_ascii=False),
            str(path),
        )
    if unmatched:
        report.warning(
            "unmatched_numbers",
            json.dumps(unmatched[:100], ensure_ascii=False),
            str(path),
        )


def markdown_cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def check_coverage(output_dir, entries, report, stats):
    path = Path(output_dir) / "coverage_matrix.md"
    if not path.is_file():
        report.error("coverage_matrix_missing", "Coverage matrix is missing: %s" % path, "coverage_matrix.md")
        return {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        report.error("coverage_matrix_unreadable", str(exc), str(path))
        return {}
    entry_ids = {entry.get("id") for entry in entries if isinstance(entry, dict)}
    statuses = {}
    for element in COVERAGE_ELEMENTS:
        matches = [line for line in lines if markdown_cells(line) and markdown_cells(line)[0] == element]
        if len(matches) != 1:
            report.error("coverage_row_invalid", "Expected exactly one row for %s; found %d." % (element, len(matches)), str(path))
            continue
        cells = markdown_cells(matches[0])
        if len(cells) < 5:
            report.error("coverage_row_columns", "Coverage row must have five columns: %s" % element, str(path))
            continue
        status = cells[1].lower()
        evidence_cell, draft_locator, rationale = cells[2], cells[3], cells[4]
        if status not in COVERAGE_STATUSES:
            report.error("coverage_status_invalid", "%s has unresolved or invalid status %r." % (element, cells[1]), str(path))
            continue
        statuses[element] = status
        references = re.findall(r"E[0-9]{3,}", evidence_cell)
        unknown = sorted(set(references) - entry_ids)
        if unknown:
            report.error("coverage_evidence_unknown", "%s references unknown evidence IDs: %s" % (element, ", ".join(unknown)), str(path))
        if status in {"covered", "partial"} and not references:
            report.error("coverage_evidence_missing", "%s requires evidence IDs for status %s." % (element, status), str(path))
        if status in {"covered", "partial"} and not draft_locator:
            report.error("coverage_locator_missing", "%s requires a draft locator for status %s." % (element, status), str(path))
        if status != "covered" and not rationale:
            report.error("coverage_rationale_missing", "%s requires a rationale or author query for status %s." % (element, status), str(path))
        stats["coverage_rows_checked"] += 1
    return statuses


def scalar_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def parameter_values_match(table_value, ledger_value):
    if isinstance(ledger_value, (dict, list)):
        try:
            return json.loads(table_value) == ledger_value
        except (json.JSONDecodeError, TypeError):
            pass
    left = scalar_text(table_value).strip()
    right = scalar_text(ledger_value).strip()
    if normalize_text(left) == normalize_text(right):
        return True
    if NUMBER_RE.fullmatch(left) and NUMBER_RE.fullmatch(right):
        try:
            return decimal.Decimal(left.replace("−", "-")) == decimal.Decimal(right.replace("−", "-"))
        except decimal.InvalidOperation:
            return False
    return False


def check_parameter_table(output_dir, entries, coverage_statuses, report, stats):
    path = Path(output_dir) / "parameter_table.csv"
    if not path.is_file():
        report.error("parameter_table_missing", "Parameter table template/output is missing: %s" % path, "parameter_table.csv")
        return
    entry_map = {entry.get("id"): entry for entry in entries if isinstance(entry, dict)}
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing_columns = sorted(PARAMETER_COLUMNS - set(reader.fieldnames or []))
            if missing_columns:
                report.error("parameter_columns_missing", "Missing columns: %s" % ", ".join(missing_columns), str(path))
                return
            rows = [row for row in reader if any(isinstance(value, str) and value.strip() for value in row.values())]
    except (OSError, csv.Error) as exc:
        report.error("parameter_table_unreadable", str(exc), str(path))
        return
    if not rows and coverage_statuses.get("Parameters") in {"covered", "partial"}:
        report.warning("parameter_table_empty", "Parameters are marked covered/partial but the parameter table has no rows; confirm that a table is unnecessary.", str(path))
    for index, row in enumerate(rows, 2):
        location = "%s row %d" % (path, index)
        name = (row.get("name") or "").strip()
        evidence_id = (row.get("evidence_id") or "").strip()
        status = (row.get("status") or "").strip()
        if not name:
            report.error("parameter_name_missing", "Parameter name is required.", location)
        if not re.fullmatch(r"E[0-9]{3,}", evidence_id):
            report.error("parameter_evidence_invalid", "A single valid evidence_id is required.", location)
            continue
        entry = entry_map.get(evidence_id)
        if entry is None:
            report.error("parameter_evidence_unknown", "Unknown evidence_id: %s" % evidence_id, location)
            continue
        if status not in STATUS_VALUES:
            report.error("parameter_status_invalid", "Invalid parameter status: %r" % status, location)
        elif status != entry.get("status"):
            report.error("parameter_status_mismatch", "Table status %r differs from ledger status %r." % (status, entry.get("status")), location)
        if not (row.get("draft_locator") or "").strip():
            report.error("parameter_locator_missing", "draft_locator is required.", location)
        if status in {"supported", "inferred", "conflict"} and not (row.get("value") or "").strip():
            report.error("parameter_value_missing", "A value is required for status %s." % status, location)
        elif status in {"supported", "inferred"} and not parameter_values_match(row.get("value") or "", entry.get("value")):
            report.error("parameter_value_mismatch", "Table value %r differs from ledger value %r." % (row.get("value"), entry.get("value")), location)
        for column in ("name", "unit"):
            if column in entry and normalize_text(row.get(column) or "") != normalize_text(scalar_text(entry[column])):
                report.error("parameter_%s_mismatch" % column, "Table %s differs from ledger." % column, location)
        scope = entry.get("scope")
        if isinstance(scope, dict):
            for column in ("object", "stage"):
                if column in scope and normalize_text(row.get(column) or "") != normalize_text(scalar_text(scope[column])):
                    report.error("parameter_%s_mismatch" % column, "Table %s differs from ledger scope." % column, location)
            if "context" in scope and normalize_text(row.get("scope") or "") != normalize_text(scalar_text(scope["context"])):
                report.error("parameter_scope_mismatch", "Table scope differs from ledger scope.context.", location)
        if status in {"supported", "inferred"}:
            source_path = (row.get("source_path") or "").strip()
            source_locator = (row.get("source_locator") or "").strip()
            if not source_path or not source_locator:
                report.error("parameter_source_missing", "Supported/inferred rows require source_path and source_locator.", location)
            else:
                matches = any(
                    isinstance(source, dict)
                    and normalize_text(source_path) == normalize_text(str(source.get("path", "")))
                    and normalize_text(source_locator) == normalize_text(str(source.get("locator", "")))
                    for source in (entry.get("sources") if isinstance(entry.get("sources"), list) else [])
                )
                if not matches:
                    report.error("parameter_source_mismatch", "Table source does not match a source in the ledger entry.", location)
        if status in {"missing", "conflict"} and not (row.get("notes") or "").strip():
            report.error("parameter_query_missing", "Missing/conflicting rows require an author query in notes.", location)
        stats["parameter_rows_checked"] += 1


def check_traceability(output_dir, entries, report):
    path = Path(output_dir) / "evidence_map.md"
    if not path.is_file():
        report.error("evidence_map_missing", "Create a manuscript-locator to evidence-ID map.", str(path))
    else:
        content = path.read_text(encoding="utf-8-sig")
        mapped = set(re.findall(r"\bE[0-9]{3,}\b", content))
        known = {entry["id"] for entry in entries}
        for evidence_id in sorted(mapped - known):
            report.error("map_evidence_unknown", "Unknown evidence ID: %s" % evidence_id, str(path))
        for entry in entries:
            if entry.get("draft_locator") and entry["id"] not in mapped:
                report.error("map_evidence_missing", "Used evidence is absent from map: %s" % entry["id"], str(path))
    queries = Path(output_dir) / "author_queries.md"
    if not queries.is_file():
        report.error("author_queries_missing", "Author-query sidecar is missing.", str(queries))
    else:
        content = queries.read_text(encoding="utf-8-sig")
        if "No queries recorded yet. Replace this line" in content:
            report.error("author_queries_placeholder", "Replace the initialized author-query placeholder.", str(queries))


def command_audit(args):
    report = Report()
    stats = {
        "quotes_checked": 0,
        "quotes_not_checked": 0,
        "artifacts_checked": 0,
        "chapter_text_checked": False,
        "unresolved_markers": 0,
        "unmatched_numbers": 0,
        "coverage_rows_checked": 0,
        "parameter_rows_checked": 0,
    }
    try:
        case = read_json(args.case)
    except Exception as exc:
        case = {}
        report.error("case_unreadable", str(exc), args.case)
    try:
        result = read_json(args.result)
    except Exception as exc:
        result = None
        report.error("result_unreadable", str(exc), args.result)
    try:
        ledger = read_json(args.ledger)
    except Exception as exc:
        ledger = None
        report.error("ledger_unreadable", str(exc), args.ledger)

    expected_case_id = case_identifier(case)
    if result is not None and not isinstance(result, dict):
        report.error("result_not_object", "result.json must be an object.", "result")
    if isinstance(result, dict):
        contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
        if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
            contract = contract["schema"]
        if isinstance(contract, dict) and ("properties" in contract or "type" in contract):
            check_schema(result, contract, report, "result")
        # A closed result contract may forbid the audit's provenance fields.
        # Validate its exact shape first, then inspect supplemental metadata.
        metadata_path = Path(args.output_dir) / "run_metadata.json"
        if isinstance(contract, dict) and contract.get("additionalProperties") is False and metadata_path.is_file():
            metadata = read_json(metadata_path)
            if isinstance(metadata, dict):
                result = dict(metadata, **result)
            else:
                report.error("metadata_not_object", "run_metadata.json must be an object.", str(metadata_path))
        actual_case_id = result.get("case_id")
        if empty_value(actual_case_id):
            report.error("case_id_missing", "result.json must contain case_id.", "result.case_id")
        elif expected_case_id is not None and str(actual_case_id) != str(expected_case_id):
            report.error("case_id_mismatch", "Expected %r but found %r." % (expected_case_id, actual_case_id), "result.case_id")
        required_fields = (names_from_list(contract.get("required"))
                           if isinstance(contract, dict) and "properties" in contract
                           else contract_fields(case))
        if args.harness_contract:
            required_fields = list(dict.fromkeys(required_fields + contract_fields(case)))
        for field in required_fields:
            if field not in result:
                report.error("contract_field_missing", "Original output_contract field is absent: %s" % field, "result")
            elif empty_value(result[field]) and not (isinstance(contract, dict) and "properties" in contract):
                report.error("contract_field_empty", "Required output_contract field is empty: %s" % field, "result.%s" % field)
            elif isinstance(result[field], (list, dict)) and not result[field]:
                report.warning("contract_field_empty_container", "Confirm that the empty container is intentional: %s" % field, "result.%s" % field)
        for field, aliases in PROVENANCE_ALIASES.items():
            if not any(contains_key(result, alias) for alias in aliases):
                report.error("provenance_field_missing", "No %s field or contract equivalent was found." % field, "result")
        if not any(not empty_value(v) for v in alias_values(result, PROVENANCE_ALIASES["status"])):
            report.error("status_empty", "A non-empty run status is required.", "result")

        artifacts = walk_artifacts(result)
        if not artifacts:
            report.warning("no_artifact_paths", "No artifact paths were recognized in result.json; inspect the contract manually.", "result")
        seen_paths = set()
        for location, value in artifacts:
            candidate = Path(value)
            if not candidate.is_absolute():
                candidate = Path(args.output_dir) / candidate
                if not candidate.exists() and re.search(r"\.(sources|source_records|evidence)(?:\.|\[)", location):
                    candidate = resolve_source(value, args.input_root, args.output_dir, args.case)
            normalized = str(candidate)
            if normalized in seen_paths:
                continue
            seen_paths.add(normalized)
            if candidate.resolve() == Path(args.report).resolve():
                # This report is written at the end of the current audit.
                continue
            if not candidate.is_file():
                report.error("artifact_not_found", "Declared artifact does not exist: %s" % candidate, location)
            elif candidate.stat().st_size == 0:
                report.error("artifact_empty", "Declared artifact is empty: %s" % candidate, location)
            else:
                stats["artifacts_checked"] += 1

    entries = []
    if ledger is not None:
        entries = check_ledger(ledger, args.input_root, args.output_dir, args.case, report, stats)
        if isinstance(ledger, dict) and ledger.get("case_id") != expected_case_id:
            report.error("ledger_case_id_mismatch", "Ledger case_id differs from input case.", "ledger.case_id")

    check_chapter(args.chapter, entries, report, stats)
    coverage_statuses = check_coverage(args.output_dir, entries, report, stats)
    check_parameter_table(args.output_dir, entries, coverage_statuses, report, stats)
    check_traceability(args.output_dir, entries, report)
    unresolved = [entry for entry in entries if isinstance(entry, dict) and entry.get("status") in {"missing", "conflict"}]
    if unresolved and isinstance(result, dict) and not any(contains_key(result, key) for key in PROVENANCE_ALIASES["uncertainty"]):
        report.error("uncertainty_missing", "Unresolved evidence requires an uncertainty disclosure.", "result")
    if unresolved and isinstance(result, dict):
        uncertainties = alias_values(result, PROVENANCE_ALIASES["uncertainty"])
        if not any(v for v in uncertainties):
            report.error("uncertainty_empty", "Unresolved evidence requires a non-empty uncertainty disclosure (or contract equivalent).", "result")

    output = {
        "case_id": result.get("case_id") if isinstance(result, dict) else expected_case_id,
        "result": str(Path(args.result).resolve()),
        "ledger": str(Path(args.ledger).resolve()),
        "chapter": str(Path(args.chapter).resolve()),
        "status": "failed" if report.errors else "passed_with_warnings" if report.warnings else "passed",
        "checks": stats,
        "errors": report.errors,
        "warnings": report.warnings,
        "summary": {"error_count": len(report.errors), "warning_count": len(report.warnings)},
        "scope_note": "Structural/textual audit only; scientific interpretation and actual execution require source review.",
    }
    write_json(args.report, output)
    summary = dict(output["summary"])
    summary.update({"status": output["status"], "report": str(Path(args.report).resolve())})
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if report.errors else 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="Create non-overwriting result/ledger skeletons and source inventory.")
    init.add_argument("--case", required=True)
    init.add_argument("--input-root", required=True)
    init.add_argument("--work-dir", required=True)
    init.add_argument("--output-dir", required=True)
    init.set_defaults(func=command_init)

    audit = subparsers.add_parser("audit", help="Audit result, evidence, artifacts, and chapter consistency.")
    audit.add_argument("--case", required=True)
    audit.add_argument("--input-root", required=True)
    audit.add_argument("--output-dir", required=True)
    audit.add_argument("--result")
    audit.add_argument("--ledger")
    audit.add_argument("--chapter", required=True)
    audit.add_argument("--report", required=True)
    audit.add_argument("--harness-contract", action="store_true", help="Retain all original top-level fields under the Bohrium runtime contract")
    audit.set_defaults(func=command_audit)
    args = parser.parse_args()
    if args.command == "audit":
        if not args.result:
            args.result = str(Path(args.output_dir) / "result.json")
        if not args.ledger:
            args.ledger = str(Path(args.output_dir) / "evidence_ledger.json")
    return args


def main():
    args = build_parser()
    try:
        return args.func(args)
    except Exception as exc:
        print("FATAL: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
