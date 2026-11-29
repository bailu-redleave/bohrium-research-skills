#!/usr/bin/env python3
"""Validate contract compliance, identifiers, and page-local PDF evidence.

Standard-library only. The JSON Schema adapter intentionally supports a documented
core and fails clearly on unsupported validation keywords instead of silently
ignoring them.
"""

import argparse
import hashlib
import copy
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import traceback
from decimal import Decimal, InvalidOperation

from pdf_index import canonical_quote, extract_pages, source_sha256, PdfIndexError


class InputError(RuntimeError):
    pass


class ContractError(RuntimeError):
    pass


class OutputWriteError(RuntimeError):
    pass


_JSON_TYPES = {"string", "number", "integer", "object", "array", "boolean", "null"}
_QUOTE_KEYS = ("quote", "evidence_quote", "verbatim_quote")
_PAGE_KEYS = ("pdf_page", "page", "page_number")
_EVIDENCE_CONTAINERS = {"evidence", "evidence_items", "evidence_records", "evidence_list", "supporting_evidence"}
_SCHEMA_DOCUMENT_KEYS = {
    "$schema", "$id", "$ref", "$defs", "definitions", "allOf", "anyOf", "oneOf", "not",
    "type", "required", "additionalProperties",
}
_UNSUPPORTED_SCHEMA_KEYS = {
    "patternProperties", "dependencies", "dependentRequired", "dependentSchemas",
    "contains", "propertyNames", "if", "then", "else", "unevaluatedProperties",
    "unevaluatedItems", "contentSchema",
}


def _object_without_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("duplicate JSON object key: {!r}".format(key))
        result[key] = value
    return result


def _invalid_constant(value):
    raise InputError("non-finite JSON number is not allowed: {}".format(value))


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise InputError("JSON number is outside the finite float range: {}".format(value))
    return number


def json_loads_strict(text):
    return json.loads(
        text,
        object_pairs_hook=_object_without_duplicates,
        parse_constant=_invalid_constant,
        parse_float=_finite_float,
    )


def load_json(path):
    try:
        return json_loads_strict(Path(path).read_text(encoding="utf-8-sig"))
    except InputError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError("cannot read valid UTF-8 JSON from {}: {}".format(path, exc))


def write_json_atomic(value, path):
    destination = Path(path).expanduser().resolve()
    temporary_name = None
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=str(destination.parent),
            prefix=destination.name + ".", suffix=".tmp", delete=False,
        ) as stream:
            temporary_name = stream.name
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
        os.replace(temporary_name, str(destination))
    except Exception as exc:
        if temporary_name:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
        raise OutputWriteError("cannot write {}: {}".format(destination, exc))


def _as_schema(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return {"type": value} if value in _JSON_TYPES else True
    if value is None:
        return True
    if isinstance(value, dict):
        return copy.deepcopy(value)
    # Examples and other annotations are not silently reinterpreted as schemas.
    return True


def _field_list_schema(fields):
    if not isinstance(fields, list) or not all(isinstance(field, str) for field in fields):
        raise ContractError("contract fields must be a list of strings")
    properties = {field: True for field in fields}
    return {
        "type": "object", "properties": properties,
        "required": list(fields), "additionalProperties": True,
    }


def normalize_contract(contract):
    """Preserve JSON Schema optionality; field lists default to required."""
    if isinstance(contract, list):
        return _field_list_schema(contract)
    if not isinstance(contract, dict):
        raise ContractError("output_contract must be an object or a list of field names")
    if isinstance(contract.get("schema"), dict):
        return normalize_contract(contract["schema"])
    schema_contract = isinstance(contract.get("properties"), dict)

    if isinstance(contract.get("properties"), dict):
        schema = copy.deepcopy(contract)
    elif "fields" in contract:
        fields = contract["fields"]
        if isinstance(fields, list) and all(isinstance(field, str) for field in fields):
            return _field_list_schema(fields)
        if isinstance(fields, dict):
            schema = {
                "type": "object",
                "properties": {key: _as_schema(value) for key, value in fields.items()},
                "additionalProperties": contract.get("additionalProperties", True),
            }
        elif isinstance(fields, list) and all(isinstance(field, dict) and "name" in field for field in fields):
            properties = {}
            required = []
            for descriptor in fields:
                name = descriptor["name"]
                if not isinstance(name, str):
                    raise ContractError("field descriptor name must be a string")
                definition = {key: copy.deepcopy(value) for key, value in descriptor.items()
                              if key not in {"name", "required"}}
                properties[name] = _as_schema(definition)
                if descriptor.get("required", True):
                    required.append(name)
            schema = {"type": "object", "properties": properties, "required": required,
                      "additionalProperties": contract.get("additionalProperties", True)}
        else:
            raise ContractError("unsupported output_contract fields shape")
    elif isinstance(contract.get("required_fields"), list):
        return _field_list_schema(contract["required_fields"])
    elif _SCHEMA_DOCUMENT_KEYS.intersection(contract):
        raise ContractError(
            "root JSON Schema must directly declare properties; root $ref/composition without properties is not supported"
        )
    else:
        # Direct field map: {"answer": {"type": "string"}, "claims": {"type": "array"}}
        # Descriptive strings are treated as annotations, not invented constraints.
        schema = {
            "type": "object",
            "properties": {key: _as_schema(value) for key, value in contract.items()},
            "additionalProperties": True,
        }

    properties = schema.get("properties")
    if not isinstance(properties, dict):
        raise ContractError("root output_contract must declare an object with properties")
    schema["type"] = "object"
    schema["properties"] = {key: _as_schema(value) for key, value in properties.items()}
    if schema_contract:
        schema.setdefault("required", [])
    else:
        schema.setdefault("required", list(properties.keys()))
    schema.setdefault("additionalProperties", True)
    return schema


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _json_equal(left, right):
    """JSON Schema equality: numeric values compare mathematically, other types exactly."""
    left_is_number = isinstance(left, (int, float)) and not isinstance(left, bool)
    right_is_number = isinstance(right, (int, float)) and not isinstance(right, bool)
    if left_is_number or right_is_number:
        return left_is_number and right_is_number and left == right
    if isinstance(left, list) or isinstance(right, list):
        return (isinstance(left, list) and isinstance(right, list) and len(left) == len(right)
                and all(_json_equal(a, b) for a, b in zip(left, right)))
    if isinstance(left, dict) or isinstance(right, dict):
        return (isinstance(left, dict) and isinstance(right, dict) and left.keys() == right.keys()
                and all(_json_equal(left[key], right[key]) for key in left))
    return type(left) is type(right) and left == right


def _type_matches(value, expected):
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    raise ContractError("unknown JSON Schema type: {!r}".format(expected))


def _resolve_ref(root_schema, reference):
    if not isinstance(reference, str) or not reference.startswith("#/"):
        raise ContractError("only local JSON Pointer $ref values are supported: {!r}".format(reference))
    target = root_schema
    for raw_part in reference[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or part not in target:
            raise ContractError("unresolved $ref: {}".format(reference))
        target = target[part]
    return target


def validate_schema(value, schema, path, root_schema, issues, root=False, active_refs=None):
    """Append validation issues; return nothing. Branch trials use local issue lists."""
    if schema is True:
        return
    if schema is False:
        issues.append({"code": 5, "path": path, "message": "value is forbidden by false schema"})
        return
    schema = _as_schema(schema)
    if schema is True:
        return
    if not isinstance(schema, dict):
        return
    unsupported = sorted(_UNSUPPORTED_SCHEMA_KEYS.intersection(schema))
    if unsupported:
        raise ContractError("unsupported JSON Schema keywords at {}: {}".format(path, unsupported))
    if active_refs is None:
        active_refs = set()

    if "$ref" in schema:
        reference = schema["$ref"]
        marker = (id(value), reference)
        if marker in active_refs:
            raise ContractError("cyclic $ref without data progress at {}: {}".format(path, reference))
        target = _resolve_ref(root_schema, reference)
        active_refs.add(marker)
        validate_schema(value, target, path, root_schema, issues, active_refs=active_refs)
        active_refs.remove(marker)
        siblings = {key: copy.deepcopy(item) for key, item in schema.items() if key != "$ref"}
        if siblings:
            validate_schema(value, siblings, path, root_schema, issues, root=root, active_refs=active_refs)
        return

    expected_type = schema.get("type")
    if expected_type is not None:
        expected_types = expected_type if isinstance(expected_type, list) else [expected_type]
        if not expected_types or not all(isinstance(item, str) for item in expected_types):
            raise ContractError("invalid type declaration at {}".format(path))
        if not any(_type_matches(value, item) for item in expected_types):
            issues.append({"code": 5, "path": path,
                           "message": "expected type {}, got {}".format(expected_type, type(value).__name__)})
            return

    if "const" in schema and not _json_equal(value, schema["const"]):
        issues.append({"code": 5, "path": path, "message": "value does not equal const"})
    if "enum" in schema:
        if not isinstance(schema["enum"], list) or not schema["enum"]:
            raise ContractError("enum must be a nonempty list at {}".format(path))
        if not any(_json_equal(value, option) for option in schema["enum"]):
            issues.append({"code": 5, "path": path, "message": "value is not in enum"})

    if "allOf" in schema:
        if not isinstance(schema["allOf"], list) or not schema["allOf"]:
            raise ContractError("allOf must be a nonempty list at {}".format(path))
        for subschema in schema["allOf"]:
            validate_schema(value, subschema, path, root_schema, issues, active_refs=active_refs)
    for keyword, exactly_one in (("anyOf", False), ("oneOf", True)):
        if keyword not in schema:
            continue
        branches = schema[keyword]
        if not isinstance(branches, list) or not branches:
            raise ContractError("{} must be a nonempty list at {}".format(keyword, path))
        successes = 0
        for branch in branches:
            local_issues = []
            validate_schema(value, branch, path, root_schema, local_issues, active_refs=active_refs)
            if not local_issues:
                successes += 1
        if successes == 0 or (exactly_one and successes != 1):
            issues.append({"code": 5, "path": path,
                           "message": "{} matched {} branches".format(keyword, successes)})
    if "not" in schema:
        local_issues = []
        validate_schema(value, schema["not"], path, root_schema, local_issues, active_refs=active_refs)
        if not local_issues:
            issues.append({"code": 5, "path": path, "message": "value matches forbidden 'not' schema"})

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            raise ContractError("properties must be an object at {}".format(path))
        required = schema.get("required", [])
        if not isinstance(required, list) or not all(isinstance(key, str) for key in required):
            raise ContractError("required must be a list of strings at {}".format(path))
        for key in required:
            if key not in value:
                issues.append({"code": 5, "path": path, "message": "missing required field {!r}".format(key)})
        for key, subschema in properties.items():
            if key in value:
                validate_schema(value[key], subschema, path + "." + key, root_schema, issues,
                                active_refs=active_refs)
        known = set(properties)
        if root:
            known.add("case_id")
        extras = [key for key in value if key not in known]
        additional = schema.get("additionalProperties", True)
        if additional is False:
            for key in extras:
                issues.append({"code": 5, "path": path + "." + key, "message": "unexpected field"})
        elif isinstance(additional, (dict, bool)) and additional is not True:
            for key in extras:
                validate_schema(value[key], additional, path + "." + key, root_schema, issues,
                                active_refs=active_refs)
        for keyword, comparator in (("minProperties", lambda n, limit: n < limit),
                                    ("maxProperties", lambda n, limit: n > limit)):
            if keyword in schema and comparator(len(value), schema[keyword]):
                issues.append({"code": 5, "path": path, "message": "violates {}".format(keyword)})

    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, list):
            for index, subschema in enumerate(items):
                if index < len(value):
                    validate_schema(value[index], subschema, "{}[{}]".format(path, index),
                                    root_schema, issues, active_refs=active_refs)
            additional_items = schema.get("additionalItems", True)
            for index in range(len(items), len(value)):
                if additional_items is False:
                    issues.append({"code": 5, "path": "{}[{}]".format(path, index),
                                   "message": "additional array item is forbidden"})
                elif additional_items is not True:
                    validate_schema(value[index], additional_items, "{}[{}]".format(path, index),
                                    root_schema, issues, active_refs=active_refs)
        elif items is not None:
            for index, item in enumerate(value):
                validate_schema(item, items, "{}[{}]".format(path, index), root_schema, issues,
                                active_refs=active_refs)
        if "minItems" in schema and len(value) < schema["minItems"]:
            issues.append({"code": 5, "path": path, "message": "fewer than minItems"})
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            issues.append({"code": 5, "path": path, "message": "more than maxItems"})
        if schema.get("uniqueItems"):
            for index, item in enumerate(value):
                if any(_json_equal(item, earlier) for earlier in value[:index]):
                    issues.append({"code": 5, "path": "{}[{}]".format(path, index),
                                   "message": "duplicate array item under JSON Schema equality"})

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            issues.append({"code": 5, "path": path, "message": "shorter than minLength"})
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            issues.append({"code": 5, "path": path, "message": "longer than maxLength"})
        if "pattern" in schema:
            try:
                matched = re.search(schema["pattern"], value)
            except (re.error, TypeError) as exc:
                raise ContractError("invalid regex at {}: {}".format(path, exc))
            if not matched:
                issues.append({"code": 5, "path": path, "message": "string does not match pattern"})

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        for keyword, violates in (
            ("minimum", lambda n, limit: n < limit),
            ("maximum", lambda n, limit: n > limit),
            ("exclusiveMinimum", lambda n, limit: n <= limit),
            ("exclusiveMaximum", lambda n, limit: n >= limit),
        ):
            if keyword in schema and violates(value, schema[keyword]):
                issues.append({"code": 5, "path": path, "message": "violates {}".format(keyword)})
        if "multipleOf" in schema:
            divisor = schema["multipleOf"]
            if (not isinstance(divisor, (int, float)) or isinstance(divisor, bool)
                    or not math.isfinite(divisor) or divisor <= 0):
                raise ContractError("multipleOf must be a positive finite number at {}".format(path))
            try:
                quotient = Decimal(str(value)) / Decimal(str(divisor))
                is_multiple = quotient == quotient.to_integral_value()
            except (InvalidOperation, ValueError) as exc:
                raise ContractError("invalid multipleOf calculation at {}: {}".format(path, exc))
            if not is_multiple:
                issues.append({"code": 5, "path": path, "message": "not a multipleOf value"})


def load_index(path):
    source = None
    pages = {}
    try:
        with Path(path).open("r", encoding="utf-8-sig") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    record = json_loads_strict(line)
                except (json.JSONDecodeError, InputError) as exc:
                    raise InputError("invalid JSONL at {}:{}: {}".format(path, line_number, exc))
                if not isinstance(record, dict):
                    raise InputError("index record must be an object at {}:{}".format(path, line_number))
                if record.get("record_type") == "source":
                    if source is not None:
                        raise InputError("multiple source headers in {}".format(path))
                    source = record
                elif record.get("record_type") == "page":
                    if source is None:
                        raise InputError("page precedes source header in {}".format(path))
                    page = record.get("page")
                    text = record.get("text")
                    if isinstance(page, bool) or not isinstance(page, int) or page < 1 or not isinstance(text, str):
                        raise InputError("invalid page record at {}:{}".format(path, line_number))
                    if page in pages:
                        raise InputError("duplicate page {} in {}".format(page, path))
                    pages[page] = text
                else:
                    raise InputError("unknown index record_type at {}:{}".format(path, line_number))
    except (OSError, UnicodeError) as exc:
        raise InputError("cannot read index {}: {}".format(path, exc))
    if source is None:
        raise InputError("missing source header in {}".format(path))
    if not isinstance(source.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", source["sha256"]):
        raise InputError("invalid source sha256 in {}".format(path))
    count = source.get("page_count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise InputError("invalid source page_count in {}".format(path))
    if sorted(pages) != list(range(1, count + 1)):
        raise InputError("index pages must exactly cover 1..page_count in {}".format(path))
    for key in ("file_name", "extraction"):
        if not isinstance(source.get(key), str) or not source[key].strip():
            raise InputError("index source requires {} in {}".format(key, path))
    if source.get("text_character_count") != sum(len(text) for text in pages.values()):
        raise InputError("index text_character_count does not match pages in {}".format(path))
    return {"path": str(path), "source": source, "pages": pages}


def walk(node, path="$", claim_context=None, in_evidence=False):
    """Walk JSON while linking only recognized evidence containers to their claim."""
    if isinstance(node, dict):
        own_claim = node.get("claim_id")
        next_context = own_claim if isinstance(own_claim, str) and not in_evidence else claim_context
        node_is_evidence = in_evidence or bool(_first_key(node, _QUOTE_KEYS) and (_first_key(node, _PAGE_KEYS) or "line_start" in node))
        yield node, path, next_context
        for key, value in node.items():
            child_in_evidence = node_is_evidence or key in _EVIDENCE_CONTAINERS
            child_context = next_context if child_in_evidence else None
            yield from walk(value, path + "." + key, child_context, child_in_evidence)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk(value, "{}[{}]".format(path, index), claim_context, in_evidence)


def _first_key(record, keys):
    for key in keys:
        if key in record:
            return key
    return None


def collect_records(result):
    claims = []
    evidence = []
    sources = []
    for node, path, claim_context in walk(result):
        if isinstance(node.get("claim_id"), str) and any(
            key in node for key in ("statement", "claim", "evidence_status", "verdict", "status")
        ):
            claims.append({"record": node, "path": path})
        quote_key = _first_key(node, _QUOTE_KEYS)
        page_key = _first_key(node, _PAGE_KEYS)
        if quote_key or page_key or "line_start" in node or "evidence_id" in node:
            evidence.append({"record": node, "path": path, "quote_key": quote_key,
                             "page_key": page_key, "claim_context": claim_context})
    # Sources come from declared source collections, not overlapping evidence duck typing.
    for container_key in ("sources", "source_metadata"):
        raw_sources = result.get(container_key)
        if isinstance(raw_sources, list):
            iterable = enumerate(raw_sources)
            for index, record in iterable:
                if isinstance(record, dict) and isinstance(record.get("source_id"), str):
                    sources.append({"record": record, "path": "$.{}[{}]".format(container_key, index)})
        elif isinstance(raw_sources, dict):
            if isinstance(raw_sources.get("source_id"), str):
                sources.append({"record": raw_sources, "path": "$." + container_key})
            else:
                for key, record in raw_sources.items():
                    if isinstance(record, dict):
                        normalized = copy.deepcopy(record)
                        normalized.setdefault("source_id", key)
                        sources.append({"record": normalized, "path": "$.{}.{}".format(container_key, key)})
    return claims, evidence, sources


def check_index_origins(indexes, pdf_paths, issues, warnings):
    """Re-extract supplied PDFs rather than trusting editable index text."""
    if not pdf_paths:
        warnings.append("Original PDFs were not supplied with --pdf; index content and its hash remain unverified against original bytes.")
        return 0
    originals = []
    for path in pdf_paths:
        candidate = Path(path).resolve()
        if not candidate.is_file():
            raise InputError("original PDF not found: {}".format(path))
        originals.append((candidate, source_sha256(candidate)))
    checked = 0
    cache = {}
    for index in indexes:
        header = index["source"]
        matches = [path for path, digest in originals if path.name == header["file_name"] and digest == header["sha256"]]
        if not matches:
            issues.append({"code": 4, "path": index["path"], "message": "index hash/file_name does not match any supplied original PDF"})
            continue
        extraction = header["extraction"]
        if extraction not in {"pdftotext", "pdftotext-layout", "pymupdf", "pymupdf-layout"}:
            warnings.append("Index {} uses {}; manual page-image verification is required.".format(index["path"], extraction))
            continue
        key = (str(matches[0]), extraction)
        if key not in cache:
            try:
                backend = "pymupdf" if extraction.startswith("pymupdf") else "pdftotext"
                cache[key] = extract_pages(
                    matches[0], layout=extraction.endswith("-layout"), backend=backend
                )[0]
            except PdfIndexError as exc:
                raise InputError("cannot re-extract original PDF: {}".format(exc))
        expected = {number: text for number, text in enumerate(cache[key], 1)}
        if index["pages"] != expected:
            issues.append({"code": 4, "path": index["path"], "message": "index text differs from fresh original-PDF extraction"})
        else:
            checked += 1
    return checked


def check_known_collections(node, issues, path="$"):
    """Do not silently drop malformed members of the default object arrays."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "claims" and isinstance(value, list):
                for number, record in enumerate(value):
                    location = "{}.{}[{}]".format(path, key, number)
                    if not isinstance(record, dict) or not isinstance(record.get("claim_id"), str) or not record["claim_id"].strip():
                        issues.append({"code": 4, "path": location, "message": "claim requires a nonempty claim_id; adapt custom contracts via --normalized"})
                    elif not any(isinstance(record.get(k), str) and record[k].strip() for k in ("statement", "claim")):
                        issues.append({"code": 4, "path": location, "message": "claim statement must be nonempty"})
            check_known_collections(value, issues, path + "." + key)
    elif isinstance(node, list):
        for number, value in enumerate(node):
            check_known_collections(value, issues, "{}[{}]".format(path, number))


def check_duplicate_ids(claims, evidence, sources, issues):
    for label, records, id_key in (("claim", claims, "claim_id"),
                                   ("evidence", evidence, "evidence_id"),
                                   ("source", sources, "source_id")):
        seen = {}
        for item in records:
            record = item["record"]
            value = record.get(id_key)
            if not isinstance(value, str) or not value:
                issues.append({"code": 4, "path": item["path"], "message": "{} ID must be a nonempty string".format(label)})
                continue
            if value in seen:
                issues.append({"code": 4, "path": item["path"] + "." + id_key,
                               "message": "duplicate {} ID {!r}; first at {}".format(label, value, seen[value])})
            else:
                seen[value] = item["path"]


def check_claim_evidence(claims, evidence, issues):
    evidence_by_id = {}
    for item in evidence:
        evidence_id = item["record"].get("evidence_id")
        if isinstance(evidence_id, str):
            evidence_by_id[evidence_id] = item
    claim_ids = {item["record"]["claim_id"] for item in claims}
    for item in evidence:
        explicit = item["record"].get("claim_id")
        if explicit is not None and (not isinstance(explicit, str) or explicit not in claim_ids):
            issues.append({"code": 4, "path": item["path"], "message": "evidence references unknown claim_id"})
        if explicit is not None and item["claim_context"] is not None and explicit != item["claim_context"]:
            issues.append({"code": 4, "path": item["path"], "message": "evidence claim_id conflicts with containing claim"})
    needs_evidence = {"direct_evidence", "inference", "contradiction", "supported",
                      "partially_supported", "contradicted"}
    for claim_item in claims:
        claim = claim_item["record"]
        status = claim.get("evidence_status", claim.get("verdict", claim.get("status")))
        claim_id = claim["claim_id"]
        linked = [item for item in evidence if item["claim_context"] == claim_id
                  or item["record"].get("claim_id") == claim_id]
        references = []
        raw_references = claim.get("evidence_ids", [])
        if isinstance(raw_references, list):
            references.extend(item for item in raw_references if isinstance(item, str))
        inline_references = claim.get("evidence")
        if isinstance(inline_references, list):
            references.extend(item for item in inline_references if isinstance(item, str))
        for reference in references:
            if reference in evidence_by_id:
                linked.append(evidence_by_id[reference])
            else:
                issues.append({"code": 4, "path": claim_item["path"], "message": "unknown evidence ID {!r}".format(reference)})
        if isinstance(raw_references, list) and any(not isinstance(item, str) for item in raw_references):
            issues.append({"code": 4, "path": claim_item["path"], "message": "evidence_ids must contain only strings"})
        elif not isinstance(raw_references, list):
            issues.append({"code": 4, "path": claim_item["path"], "message": "evidence_ids must be an array"})
        if isinstance(status, str) and status in needs_evidence and not linked:
            issues.append({"code": 4, "path": claim_item["path"],
                           "message": "claim status {!r} requires linked evidence".format(status)})
        if status == "inference" and not claim.get("derivation"):
            issues.append({"code": 4, "path": claim_item["path"], "message": "inference requires a derivation"})
        if status == "not_reported" and not claim.get("search_scope"):
            issues.append({"code": 4, "path": claim_item["path"], "message": "not_reported requires an inspected search_scope"})


def _source_candidates(item, indexes, source_records):
    evidence = item["record"]
    candidates = list(indexes)
    source_id = evidence.get("source_id", evidence.get("source"))
    if not isinstance(source_id, str):
        source_id = None
    linked_source = None
    if source_id is not None:
        for source_item in source_records:
            if source_item["record"].get("source_id") == source_id:
                linked_source = source_item["record"]
                break
        if linked_source is not None:
            if isinstance(linked_source.get("sha256"), str):
                candidates = [index for index in candidates
                              if index["source"].get("sha256") == linked_source["sha256"]]
            if isinstance(linked_source.get("file_name"), str):
                candidates = [index for index in candidates
                              if index["source"].get("file_name") == linked_source["file_name"]]
            if "sha256" not in linked_source and "file_name" not in linked_source:
                candidates = [index for index in candidates
                              if index["source"].get("source_id") == source_id]
        else:
            # An unknown explicit source ID must fail closed, even with one index.
            candidates = [index for index in candidates
                          if index["source"].get("source_id") == source_id
                          or index["source"].get("file_name") == source_id]
    elif isinstance(evidence.get("file_name"), str):
        candidates = [index for index in candidates
                      if index["source"].get("file_name") == evidence["file_name"]]
    elif source_records:
        # A declared source registry requires an explicit evidence-to-source link.
        return []
    extraction = evidence.get("extraction")
    if isinstance(extraction, str):
        candidates = [index for index in candidates if index["source"].get("extraction") == extraction]
    return candidates


NUMBER_TOKEN = re.compile(r"[+\-−±]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+\-−]?\d+)?")


def quote_offsets(region, quote):
    """Keep literal spans, excluding boundaries that cut a written number in two."""
    candidates = list(re.finditer(r"(?=" + re.escape(quote) + r")", region))
    if not candidates:
        return []
    cuts = {edge for match in candidates for edge in (match.start(), match.start() + len(quote))}
    invalid = set()
    positions = iter(sorted(cuts))
    position = next(positions, None)
    for token in NUMBER_TOKEN.finditer(region):
        while position is not None and position < token.end():
            if token.start() < position:
                invalid.add(position)
            position = next(positions, None)
        if position is None:
            break
    return [match.start() for match in candidates
            if match.start() not in invalid and match.start() + len(quote) not in invalid]


def check_evidence_quotes(evidence, indexes, source_records, issues, warnings):
    matches = []
    for item in evidence:
        record = item["record"]
        path = item["path"]
        text_mode = "line_start" in record
        if not item["quote_key"] or text_mode == bool(item["page_key"]):
            issues.append({"code": 4, "path": path, "message": "evidence requires both a quote and a PDF page or a text line range (choose one locator)"})
            continue
        quote = record[item["quote_key"]]
        locator_key = "line_start" if text_mode else item["page_key"]
        start_line = record[locator_key]
        end_line = record.get("line_end", start_line) if text_mode else start_line
        if not isinstance(quote, str) or not canonical_quote(quote):
            issues.append({"code": 4, "path": path + "." + item["quote_key"],
                           "message": "evidence quote must be a nonempty string"})
            continue
        if type(start_line) is not int or type(end_line) is not int or not 1 <= start_line <= end_line:
            issues.append({"code": 4, "path": path + "." + locator_key,
                           "message": "Text line range must use positive, ordered integers" if text_mode else "PDF page must be an integer"})
            continue
        candidates = _source_candidates(item, [index for index in indexes if ("lines" in index) == text_mode], source_records)
        if len(candidates) != 1:
            issues.append({"code": 4, "path": path,
                           "message": "evidence source resolves to {} indexes; add source_id/sha256/extraction".format(len(candidates))})
            continue
        index = candidates[0]
        if text_mode:
            lines = index["lines"]
            if end_line > len(lines):
                issues.append({"code": 4, "path": path + "." + locator_key, "message": "text locator is outside the source lines"})
                continue
            locator = {"line_start": start_line, "line_end": end_line}
            scope = "text lines {}–{}".format(start_line, end_line)
            region = "\n".join(lines[start_line - 1:end_line])
        else:
            if start_line not in index["pages"]:
                issues.append({"code": 4, "path": path + "." + locator_key,
                               "message": "PDF page {} is absent; available range 1..{}".format(start_line, len(index["pages"]))})
                continue
            locator = {"pdf_page": start_line}
            scope = "PDF page {}".format(start_line)
            region = index["pages"][start_line]
        region_text = canonical_quote(region)
        needle = canonical_quote(quote)
        offsets = quote_offsets(region_text, needle)
        if not offsets:
            issues.append({"code": 4, "path": path + "." + item["quote_key"],
                           "message": "exact normalized quote not found on {} in {}".format(
                               scope, index["source"].get("file_name"))})
            continue
        start = record.get("normalized_char_start")
        if "normalized_char_start" in record and (type(start) is not int or start not in offsets):
            issues.append({"code": 4, "path": path + ".normalized_char_start",
                           "message": "offset does not identify an exact quote occurrence in this normalized region"})
        elif len(offsets) > 1 and start is None:
            warnings.append("{}: quote occurs {} times in the same region; verify section or specify normalized_char_start.".format(path, len(offsets)))
        matches.append({"path": path, "evidence_id": record.get("evidence_id"), **locator,
                        "file_name": index["source"]["file_name"], "source_sha256": index["source"]["sha256"],
                        "extraction": index["source"]["extraction"], "quote_length": len(needle),
                        "normalized_char_starts": offsets, "selected_start": start if type(start) is int and start in offsets else offsets[0] if len(offsets) == 1 else None})
    return matches


def load_text_source(file_name):
    file = Path(file_name)
    try:
        data = file.read_bytes()
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise InputError("cannot read UTF-8 text source {}: {}".format(file, exc)) from exc
    if "\x00" in text:
        raise InputError("text source contains NUL bytes: {}".format(file))
    return {"source": {"file_name": file.name, "sha256": hashlib.sha256(data).hexdigest(),
                       "extraction": "utf8-text"}, "lines": text.splitlines()}


def check_verification_targets(targets, claims, issues):
    """Check one unchanged verdict record per explicitly requested target."""
    if not isinstance(targets, list) or not targets:
        raise InputError("verification target manifest must be a nonempty array")
    expected = {}
    for item in targets:
        if not isinstance(item, dict):
            raise InputError("each verification target must be an object")
        target_id, statement = item.get("target_id"), item.get("statement")
        if not isinstance(target_id, str) or not target_id.strip() or target_id in expected:
            raise InputError("verification target IDs must be unique nonempty strings")
        if not isinstance(statement, str) or not statement.strip():
            raise InputError("verification target must include its original statement")
        expected[target_id] = statement
    observed = set()
    primaries = {item["record"]["claim_id"]: item["record"] for item in claims
                 if not item["record"].get("parent_claim_id")}
    for item in claims:
        record = item["record"]
        parent = record.get("parent_claim_id")
        if parent:
            primary = primaries.get(parent) if isinstance(parent, str) else None
            if primary is None or primary.get("target_id") != record.get("target_id"):
                issues.append({"code": 4, "path": item["path"], "message": "child claim must refer to a primary verdict for the same target"})
            continue
        target_id = record.get("target_id")
        location = item["path"]
        if not isinstance(target_id, str) or target_id not in expected:
            issues.append({"code": 4, "path": location, "message": "primary verdict has unknown or missing target_id"})
            continue
        if target_id in observed:
            issues.append({"code": 4, "path": location, "message": "more than one primary verdict for target " + target_id})
        observed.add(target_id)
        statement = record.get("target_statement", record.get("statement", record.get("claim")))
        if not isinstance(statement, str) or canonical_quote(statement) != canonical_quote(expected[target_id]):
            issues.append({"code": 4, "path": location, "message": "primary verdict altered the original target statement"})
        verdict = record.get("evidence_status", record.get("verdict", record.get("status")))
        if not isinstance(verdict, str) or not verdict.strip():
            issues.append({"code": 4, "path": location, "message": "primary target verdict has no status"})
    for target_id in sorted(set(expected) - observed):
        issues.append({"code": 4, "path": "$.claims", "message": "missing primary verdict for target " + target_id})
    return len(expected)


def check_source_hashes(sources, indexes, issues):
    for item in sources:
        source = item["record"]
        sha256 = source.get("sha256")
        if not isinstance(sha256, str):
            issues.append({"code": 4, "path": item["path"], "message": "file source requires sha256"})
            continue
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            issues.append({"code": 4, "path": item["path"] + ".sha256",
                           "message": "SHA-256 must be 64 lowercase hexadecimal characters"})
            continue
        same_name = [index for index in indexes if index["source"].get("file_name") == source.get("file_name")]
        if len(same_name) >= 1 and not any(index["source"]["sha256"] == sha256 for index in same_name):
            issues.append({"code": 4, "path": item["path"] + ".sha256",
                           "message": "source hash does not match supplied index for the same file_name"})


def build_parser():
    parser = argparse.ArgumentParser(description="Validate a nanopublication result against a case and PDF indexes.")
    parser.add_argument("--case", required=True, help="Input case.json")
    parser.add_argument("--result", required=True, help="Result JSON to validate")
    parser.add_argument("--index", action="append", default=[], help="pdf_index.py JSONL; repeat for multiple sources")
    parser.add_argument("--pdf", action="append", default=[], help="Original PDF; repeat to verify indexed hashes and re-extract text")
    parser.add_argument("--text", action="append", default=[], help="Original UTF-8 text used as evidence with line_start / line_end")
    parser.add_argument("--normalized", help="Optional internal evidence sidecar for contracts using different field names; must retain case_id")
    parser.add_argument("--verification-targets", help="Optional JSON array of original target_id/statement records for verification tasks")
    parser.add_argument("--harness-contract", action="store_true", help="Bohrium runtime: retain all original top-level contract fields, including optional properties")
    parser.add_argument("--report", help="Optional validation report JSON path")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    protected = [args.case, args.result] + args.index + args.pdf + args.text
    protected.extend(path for path in (args.normalized, args.verification_targets) if path)
    if args.report and any(Path(args.report).resolve() == Path(path).resolve() for path in protected):
        print("Input error: --report must not overwrite case, result, index, or original PDF.", file=sys.stderr)
        return 2
    report = {"ok": False, "errors": [], "warnings": [], "counts": {}}
    try:
        case = load_json(args.case)
        result = load_json(args.result)
        if not isinstance(case, dict) or "case_id" not in case or "output_contract" not in case:
            raise InputError("case.json must contain case_id and output_contract")
        if not isinstance(result, dict):
            raise InputError("result.json must be a JSON object")
        schema = normalize_contract(case["output_contract"])
        if args.harness_contract:
            schema["required"] = list(dict.fromkeys(schema.get("required", []) + list(schema.get("properties", {}))))
        indexes = [load_index(path) for path in args.index]
        normalized = load_json(args.normalized) if args.normalized else result
        if not isinstance(normalized, dict):
            raise InputError("normalized evidence must be an object")
        if args.normalized and (type(normalized.get("case_id")) is not type(case["case_id"]) or normalized.get("case_id") != case["case_id"]):
            raise InputError("normalized evidence case_id must match input exactly")
        claims, evidence, sources = collect_records(normalized)
        issues = []
        warnings = []
        verified_indexes = check_index_origins(indexes, args.pdf, issues, warnings) if indexes or args.pdf else 0
        text_sources = [load_text_source(path) for path in dict.fromkeys(map(str, map(Path, args.text)))]
        check_known_collections(normalized, issues)
        targets_checked = (check_verification_targets(load_json(args.verification_targets), claims, issues)
                           if args.verification_targets else 0)
        if not claims:
            warnings.append("No recognizable claims were checked; JSON validity alone does not verify scientific evidence coverage.")
        if args.normalized:
            warnings.append("Normalized-sidecar to delivered-result semantic alignment requires manual review.")
        if "case_id" not in result:
            issues.append({"code": 5, "path": "$.case_id", "message": "missing required case_id"})
        elif type(result["case_id"]) is not type(case["case_id"]) or result["case_id"] != case["case_id"]:
            issues.append({"code": 5, "path": "$.case_id",
                           "message": "case_id must exactly match the input value and JSON type"})
        validate_schema(result, schema, "$", schema, issues, root=True)
        # Explicit finite-number check also covers fields not constrained by a schema.
        _canonical_json(result)
        check_duplicate_ids(claims, evidence, sources, issues)
        check_claim_evidence(claims, evidence, issues)
        check_source_hashes(sources, indexes + text_sources, issues)
        matches = check_evidence_quotes(evidence, indexes + text_sources, sources, issues, warnings)
        report = {
            "ok": not issues,
            "case_id": case["case_id"],
            "errors": issues,
            "warnings": warnings,
            "quote_matches": matches,
            "counts": {"claims": len(claims), "evidence": len(evidence),
                       "sources": len(sources), "indexes": len(indexes), "original_indexes_verified": verified_indexes,
                       "verification_targets": targets_checked, "original_text_files": len(text_sources)},
            "scope": "JSON/contract, IDs, claim-evidence linkage, source hashes, and normalized page or text range quotes; semantic sufficiency still requires review",
        }
        if args.report:
            write_json_atomic(report, args.report)
        if issues:
            for issue in issues:
                print("{}: {}".format(issue["path"], issue["message"]), file=sys.stderr)
            print("Validation failed with {} issue(s).".format(len(issues)), file=sys.stderr)
            return 5 if any(issue["code"] == 5 for issue in issues) else 4
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except InputError as exc:
        report["errors"] = [{"code": 2, "path": "$", "message": str(exc)}]
        if args.report:
            try:
                write_json_atomic(report, args.report)
            except OutputWriteError:
                pass
        print("Input error: {}".format(exc), file=sys.stderr)
        return 2
    except ContractError as exc:
        report["errors"] = [{"code": 2, "path": "$.output_contract", "message": str(exc)}]
        if args.report:
            try:
                write_json_atomic(report, args.report)
            except OutputWriteError:
                pass
        print("Contract error: {}".format(exc), file=sys.stderr)
        return 2
    except OutputWriteError as exc:
        print(str(exc), file=sys.stderr)
        return 6
    except Exception as exc:
        report["errors"] = [{"code": 1, "path": "$", "message": "unexpected internal error: {}".format(exc)}]
        if args.report:
            try:
                write_json_atomic(report, args.report)
            except OutputWriteError:
                pass
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
