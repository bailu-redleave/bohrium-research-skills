#!/usr/bin/env python3
"""Validate final result.json against the original case output contract."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

DEFAULT_FIELDS = {
    "case_id": {"type": "string"},
    "status": {"type": "string"},
    "answer": {"type": "string"},
    "sources": {"type": "array"},
    "graph": {"type": "object"},
    "queries": {"type": "array"},
    "uncertainties": {"type": "array"},
    "change_records": {"type": "array"},
    "artifacts": {"type": "array"},
    "validation": {"type": "object"},
}
CONTRACT_METADATA = {
    "title",
    "description",
    "type",
    "required",
    "required_fields",
    "additionalProperties",
    "$schema",
    "format",
    "file",
    "filename",
    "path",
    "output_file",
    "result_file",
    "output_path",
    "version",
    "schema_version",
    "encoding",
    "notes",
    "instructions",
    "deliverables",
    "artifacts_required",
    "example",
    "examples",
}
SCHEMA_WRAPPERS = ("schema", "result_schema", "json_schema", "output_schema")


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def graph_hash(graph):
    raw = json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def normalize_field_spec(value):
    if isinstance(value, str):
        return {"type": value}
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    return {"type": str(value)}


def contract_fields(contract):
    if not contract:
        return DEFAULT_FIELDS
    if isinstance(contract, list):
        fields = {}
        for item in contract:
            if isinstance(item, str):
                fields[item] = {}
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("id")
                if name:
                    fields[name] = normalize_field_spec(item)
        return fields
    if not isinstance(contract, dict):
        raise ValueError("output_contract must be an object or field list")
    for wrapper_key in SCHEMA_WRAPPERS:
        if isinstance(contract.get(wrapper_key), dict):
            return contract_fields(contract[wrapper_key])
    if isinstance(contract.get("properties"), dict):
        fields = {name: normalize_field_spec(spec) for name, spec in contract["properties"].items()}
        for name in (contract.get("required") or contract.get("required_fields") or []):
            fields.setdefault(name, {})
        return fields
    if isinstance(contract.get("fields"), list):
        return contract_fields(contract["fields"])
    if isinstance(contract.get("fields"), dict):
        return {name: normalize_field_spec(spec) for name, spec in contract["fields"].items()}
    if isinstance(contract.get("types"), dict):
        fields = {name: normalize_field_spec(spec) for name, spec in contract["types"].items()}
        for name in (contract.get("required") or contract.get("required_fields") or []):
            fields.setdefault(name, {})
        return fields
    req_list = contract.get("required") or contract.get("required_fields") or []
    if req_list:
        fields = {}
        for name in req_list:
            spec = contract.get(name)
            fields[name] = normalize_field_spec(spec) if isinstance(spec, (dict, str)) else {}
        for name, spec in contract.items():
            if name not in CONTRACT_METADATA and isinstance(spec, dict) and name not in fields:
                fields[name] = normalize_field_spec(spec)
        return fields
    fields = {
        name: normalize_field_spec(spec)
        for name, spec in contract.items()
        if name not in CONTRACT_METADATA
    }
    return fields


def _contract_meta(contract):
    if not isinstance(contract, dict):
        return None, True
    for wrapper_key in SCHEMA_WRAPPERS:
        if isinstance(contract.get(wrapper_key), dict):
            return _contract_meta(contract[wrapper_key])
    req = contract.get("required") or contract.get("required_fields")
    addl = contract.get("additionalProperties", True)
    return (set(req) if isinstance(req, list) else None), (addl is not False)


def type_matches(value, expected):
    if not expected:
        return True
    if isinstance(expected, list):
        return any(type_matches(value, item) for item in expected)
    mapping = {
        "string": str,
        "str": str,
        "object": dict,
        "dict": dict,
        "array": list,
        "list": list,
        "number": (int, float),
        "float": (int, float),
        "integer": int,
        "int": int,
        "boolean": bool,
        "bool": bool,
        "null": type(None),
        "path": str,
        "file": str,
        "url": str,
    }
    python_type = mapping.get(str(expected).lower())
    if python_type is None:
        return True
    if str(expected).lower() in ("number", "float") and isinstance(value, bool):
        return False
    if str(expected).lower() in ("integer", "int") and isinstance(value, bool):
        return False
    return isinstance(value, python_type)


def artifact_paths(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [path for item in value for path in artifact_paths(item)]
    if isinstance(value, dict):
        paths = []
        for key, child in value.items():
            if key in ("path", "file", "file_path", "output_path", "relative_path"):
                paths.extend(artifact_paths(child))
            elif key in ("artifacts", "files", "outputs"):
                paths.extend(artifact_paths(child))
        return paths
    return []


def validate_result(case, result, graph, query_payload, graph_validation, output_dir):
    errors = []
    warnings = []
    checks = []

    def error(code, message):
        errors.append({"code": code, "message": message})

    def warning(code, message):
        warnings.append({"code": code, "message": message})

    raw_contract = case.get("output_contract") if isinstance(case, dict) else None
    explicit_required, addl_allowed = _contract_meta(raw_contract)
    try:
        fields = contract_fields(raw_contract)
    except Exception as exc:
        fields = {}
        error("contract_parse", str(exc))

    for name, spec in fields.items():
        if name not in result:
            if explicit_required is not None and name not in explicit_required:
                warning("contract_optional_field", f"Optional output_contract field absent: {name}")
            else:
                error("contract_field", f"Missing original output_contract field: {name}")
            continue
        value = result[name]
        expected_type = spec.get("type")
        if not type_matches(value, expected_type):
            error("contract_type", f"Field {name} must have type {expected_type}, got {type(value).__name__}")
        if "enum" in spec and value not in spec["enum"]:
            error("contract_enum", f"Field {name} value {value!r} is outside {spec['enum']}")
        if "required" in spec and spec["required"] and value is None:
            error("contract_required", f"Field {name} cannot be null")

    if not addl_allowed:
        allowed_keys = set(fields.keys()) | {"case_id"}
        extra_keys = sorted(set(result.keys()) - allowed_keys)
        if extra_keys:
            error("contract_additional_properties", f"Undeclared keys present despite additionalProperties=false: {extra_keys}")

    expected_case = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    if expected_case is not None and ("case_id" in result or addl_allowed):
        if type(result.get("case_id")) is not type(expected_case) or result.get("case_id") != expected_case:
            error("case_id", f"result.case_id must equal {expected_case!r}")
    if "case_id" in result and graph.get("case_id") != result.get("case_id") and str(graph.get("case_id")) != str(result.get("case_id")):
        error("graph_case_id", "Embedded/file graph case_id differs from result.case_id")

    status = result.get("status", result.get("run_status"))
    is_terminal_empty_failure = status in ("failed", "unable_to_judge") and not (graph.get("nodes") or [])
    fingerprint = graph_hash(graph)
    if not is_terminal_empty_failure:
        if graph_validation.get("valid") is not True:
            error("graph_validation", "Graph/query validation is not valid")
        if graph_validation.get("graph_sha256") != fingerprint:
            error("stale_graph_validation", "validation.json was not produced from the final graph")
        if graph_validation.get("query_results_sha256") != graph_hash(query_payload):
            error("query_validation_fingerprint", "validation.json did not verify this exact query result payload")
    actual_queries = query_payload.get("queries") or []
    if query_payload.get("graph_sha256") != fingerprint:
        error("stale_queries", "query-results.json was not produced from the final graph")
    if not is_terminal_empty_failure and len(actual_queries) < 3:
        error("query_count", "Final result requires at least three executed queries")
    if query_payload.get("invalid_query_count"):
        error("invalid_query", "Final query payload contains invalid queries")

    for key in ("graph", "knowledge_graph", "knowledgeGraph"):
        embedded = result.get(key)
        if isinstance(embedded, dict) and "nodes" in embedded and "edges" in embedded:
            if embedded != graph:
                error("embedded_graph", f"result.{key} differs from knowledge-graph.json")
    for key in ("queries", "query_results"):
        if key not in result:
            continue
        embedded = result[key]
        if isinstance(embedded, dict) and "queries" in embedded:
            if embedded != query_payload:
                error("embedded_queries", f"result.{key} differs from query-results.json")
        elif isinstance(embedded, list) and all(isinstance(item, dict) for item in embedded):
            if embedded != actual_queries:
                error("embedded_queries", f"result.{key} differs from the executed query array")
        elif isinstance(embedded, list) and embedded and all(isinstance(item, str) for item in embedded):
            expected_ids = [item.get("query_id") for item in actual_queries]
            if embedded != expected_ids:
                error("embedded_query_ids", f"result.{key} query IDs differ from executed queries")

    output_dir = output_dir.resolve()
    declared_artifacts = artifact_paths(result.get("artifacts") or result.get("outputs") or [])
    for raw_path in declared_artifacts:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = output_dir / candidate
        try:
            resolved = candidate.resolve()
            resolved.relative_to(output_dir)
        except Exception:
            error("artifact_scope", f"Artifact is outside output_dir: {raw_path}")
            continue
        if not resolved.is_file():
            error("artifact_missing", f"Declared artifact does not exist: {raw_path}")
        elif resolved.stat().st_size == 0:
            error("artifact_empty", f"Declared artifact is empty: {raw_path}")
    if not declared_artifacts:
        warning("artifact_list", "No artifacts were declared in result.json")

    status = result.get("status", result.get("run_status"))
    source_count = len(graph.get("sources") or [])
    if status == "success":
        if not actual_queries or not graph.get("nodes"):
            error("success_completeness", "Success requires a nonempty graph and executed queries")
        if source_count > 1 and not any(
            item.get("type") == "compare"
            and item.get("status") == "answered"
            and (item.get("comparison") or {}).get("comparison_status") == "cross_source"
            for item in actual_queries
        ):
            error("success_cross_source", "Success on a multi-source graph requires an executed cross-source compare query")
        if any(u.get("kind") in ("missing_material", "parse_failure") for u in graph.get("uncertainties", [])):
            error("success_despite_material_failure", "Status cannot be 'success' when missing_material or parse_failure uncertainties exist; use 'partial'")
    elif status in ("partial", "failed", "unable_to_judge"):
        uncertainty = result.get("uncertainties") or result.get("limitations") or result.get("error")
        if not uncertainty:
            error("partial_explanation", f"Status {status} requires uncertainties, limitations or error details")
    elif status is not None and "status" in fields:
        if "enum" not in fields["status"]:
            warning("status_value", f"Unrecognized status {status!r}; verify the task contract")

    checks.append(
        {
            "contract_fields": len(fields),
            "declared_artifacts": len(declared_artifacts),
            "queries": len(actual_queries),
            "graph_sha256": fingerprint,
            "status": status,
        }
    )
    return errors, warnings, checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--graph", default="/app/output/knowledge-graph.json")
    parser.add_argument("--query-results", default="/app/output/query-results.json")
    parser.add_argument("--graph-validation", default="/app/output/validation.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--output", default="/app/output/result-validation.json")
    args = parser.parse_args()
    inputs = (args.case, args.result, args.graph, args.query_results, args.graph_validation)
    if Path(args.output).resolve() in {Path(path).resolve() for path in inputs if path}:
        parser.error("--output must be distinct from result, graph and validation inputs")
    graph = None
    try:
        case = load_json(args.case)
        result = load_json(args.result)
        graph = load_json(args.graph)
        query_payload = load_json(args.query_results)
        graph_validation = load_json(args.graph_validation)
        errors, warnings, checks = validate_result(
            case, result, graph, query_payload, graph_validation, Path(args.output_dir)
        )
    except Exception as exc:
        errors = [{"code": "result_validator_exception", "message": str(exc)}]
        warnings = []
        checks = []
    report = {
        "valid": not errors,
        "graph_sha256": graph_hash(graph) if isinstance(graph, dict) else None,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }
    dump_json(args.output, report)
    print(json.dumps({"valid": report["valid"], "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
