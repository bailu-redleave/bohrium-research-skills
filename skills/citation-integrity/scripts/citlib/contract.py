#!/usr/bin/env python3
"""Strict Bohrium output_contract & JSON Schema validator."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .common import CitationToolError, read_text, strict_json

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
            properties: Dict[str, object] = {}
            required: List[str] = []
            for name, descriptor in zip(names, fields):
                properties[name] = {k: v for k, v in descriptor.items() if k not in {"name", "key", "field", "required"}}
                if descriptor.get("required", True):
                    required.append(name)
            return {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": contract.get("additionalProperties", True),
            }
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


def json_type_equal(left: object, right: object) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(json_type_equal(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(json_type_equal(a, b) for a, b in zip(left, right))
    return left == right and (type(left) is type(right) or (isinstance(left, (int, float)) and isinstance(right, (int, float))))


def validate_contract_value(
    value: object,
    schema: object,
    path: str,
    errors: List[Dict[str, object]],
    manual: List[Dict[str, object]],
) -> None:
    if schema is False:
        errors.append({"code": "false_schema", "path": path})
        return
    if schema is True:
        return
    if isinstance(schema, str) and schema in JSON_SCHEMA_TYPES:
        schema = {"type": schema}
    if not isinstance(schema, dict):
        manual.append({"code": "unsupported_schema_shape", "path": path})
        return
    if not schema:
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
    elif isinstance(value, list) and "items" in schema:
        items_schema = schema["items"]
        if isinstance(items_schema, (dict, bool)):
            for idx, item in enumerate(value):
                validate_contract_value(item, items_schema, f"{path}[{idx}]", errors, manual)
        else:
            manual.append({"code": "unsupported_tuple_items_schema", "path": path})


def artifact_paths(value: object) -> List[str]:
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
                found.extend(artifact_paths(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(artifact_paths(item))
    return list(dict.fromkeys(found))


def check_contract(
    case_path: Path,
    result_path: Path,
    output_root: Path,
    harness_contract: bool = False,
    report_path: Optional[Path] = None,
) -> Dict[str, object]:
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

    resolved_root = output_root.resolve()
    try:
        result_path.resolve().relative_to(resolved_root)
    except ValueError:
        errors.append({"code": "result_outside_output_root", "path": str(result_path)})

    expected_case_id = case.get("case_id", case.get("id"))
    if expected_case_id is None:
        errors.append({"code": "case_id_missing_from_case", "message": "case.json has neither case_id nor id"})
    if "case_id" not in result:
        errors.append({"code": "case_id_missing_from_result", "message": "result.json must contain case_id"})
    elif expected_case_id is not None and (type(result["case_id"]) is not type(expected_case_id) or result["case_id"] != expected_case_id):
        errors.append({"code": "case_id_mismatch", "expected": expected_case_id, "observed": result["case_id"]})

    schema: Optional[Dict[str, object]] = None
    required: List[str] = []
    if "output_contract" not in case:
        errors.append({"code": "output_contract_missing", "message": "case.json has no output_contract"})
    else:
        try:
            schema = contract_schema(case["output_contract"])
            if harness_contract:
                schema["required"] = list(dict.fromkeys(list(schema.get("required", [])) + list(schema.get("properties", {}))))
            required = list(schema.get("required", []))
        except CitationToolError as exc:
            manual.append({"code": "unparsed_output_contract", "detail": str(exc)})

    missing = [name for name in required if name not in result]
    if missing:
        errors.append({"code": "required_fields_missing", "fields": missing})
    if schema is not None and isinstance(schema.get("properties"), dict):
        props = dict(schema["properties"])
        props.setdefault("case_id", {})
        check_schema = {**schema, "properties": props}
        validate_contract_value(result, check_schema, "$", errors, manual)

    if result.get("status") == "in_progress":
        errors.append({"code": "status_still_in_progress", "message": "Final result cannot remain in_progress"})

    checked_paths: List[Dict[str, object]] = []
    resolved_report = report_path.resolve() if report_path else None
    for raw_path in artifact_paths(result):
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = resolved_root / candidate
        try:
            resolved = candidate.resolve()
            resolved.relative_to(resolved_root)
        except (OSError, ValueError):
            errors.append({"code": "artifact_outside_output", "path": raw_path})
            continue
        if resolved_report is not None and resolved == resolved_report:
            raise CitationToolError(f"Report path collides with declared deliverable: {raw_path}")
        exists = resolved.is_file()
        size = resolved.stat().st_size if exists else 0
        checked_paths.append({"path": raw_path, "resolved": str(resolved), "exists": exists, "bytes": size})
        if not exists:
            errors.append({"code": "artifact_missing", "path": raw_path})
        elif size == 0:
            errors.append({"code": "artifact_empty", "path": raw_path})

    if not any(k in result for k in ("uncertainties", "uncertainty")):
        warnings.append({"code": "uncertainty_field_not_detected", "message": "Confirm contract records uncertainties."})
    if not any(k in result for k in ("sources", "source_records", "evidence")):
        warnings.append({"code": "source_field_not_detected", "message": "Confirm contract records sources/evidence."})
    if not any(k in result for k in ("change_records", "changes", "change_log")):
        warnings.append({"code": "change_field_not_detected", "message": "Confirm contract records changes."})

    return {
        "case": str(case_path),
        "result": str(result_path),
        "output_root": str(resolved_root),
        "required_fields": required,
        "artifact_paths": checked_paths,
        "errors": errors,
        "warnings": warnings,
        "manual_checks": manual,
        "status": "failed" if errors else ("manual_review_required" if manual else "passed"),
    }
