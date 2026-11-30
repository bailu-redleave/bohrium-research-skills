#!/usr/bin/env python3
"""Validate structural delivery requirements and referenced local artifact paths.

This standard-library check does not assess scientific truth, layout quality, or
compiler success. It retains every declared output-contract field, permits honest
partial results with null or explicitly unavailable artifacts, and requires
claimed final deliverables to reside under the declared output directory.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import tempfile
from typing import Any, Iterator

from latex_build import file_hash, has_pdf_header, tree_hash


PATH_KEYS = {
    "path",
    "file",
    "file_path",
    "source_path",
    "input_path",
    "original_path",
    "before_path",
    "after_path",
    "old_path",
    "deleted_path",
    "pdf_path",
    "preview_path",
    "artifact_path",
    "report_path",
    "log_path",
}
DELIVERY_LOCATION_HINTS = {
    "main_artifact",
    "compiled_pdf",
    "deliverable",
    "deliverables",
    "artifact",
    "artifacts",
    "editable_project",
    "preview",
    "previews",
    "build_report",
    "validation_report",
    "manuscript",
    "latex_source",
    "pdf_path",
    "preview_path",
    "artifact_path",
    "report_path",
    "log_path",
}
PROVENANCE_LEAF_KEYS = {"source_path", "input_path", "original_path", "before_path", "after_path", "old_path", "deleted_path"}
PROVENANCE_ANCESTORS = {"changes", "change_records", "modifications", "revision_history", "provenance", "fact_sources", "source_changes"}
ARTIFACT_SCALAR_FIELDS = {"main_artifact", "compiled_pdf", "editable_project", "build_report", "validation_report", "manuscript", "latex_source"}
ARTIFACT_LIST_FIELDS = {"artifacts", "deliverables", "previews"}
COMPLETED_STATUSES = {"complete", "completed", "success", "succeeded"}
EXPLANATION_KEYS = ("reason", "error", "failure", "diagnostic", "uncertainty", "message", "description")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="Original case.json")
    parser.add_argument("--output", required=True, help="Root directory for relative output artifact paths")
    parser.add_argument("--result", required=True, help="Delivered result.json")
    parser.add_argument("--report", required=True, help="Path for this JSON validation report")
    parser.add_argument("--harness-contract", action="store_true", help="Retain all original top-level fields under the Bohrium runtime contract")
    parser.add_argument("--build-report", type=Path, help="Verify the claimed compile against the current PDF and delivered source tree")
    parser.add_argument(
        "--require",
        action="append",
        default=[],
        metavar="RELATIVE_PATH",
        help="Additional required output file or directory; may be repeated",
    )
    return parser.parse_args()


def read_json(path: Path) -> Any:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result
    def invalid(value):
        raise ValueError(f"Non-finite JSON number: {value}")
    def finite(value):
        number = float(value)
        if not math.isfinite(number): invalid(value)
        return number
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle, object_pairs_hook=pairs, parse_constant=invalid, parse_float=finite)


def delivery_schema(contract: Any) -> dict[str, Any]:
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        return delivery_schema(contract["schema"])
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        return contract
    fields = contract.get("fields", contract) if isinstance(contract, dict) else contract
    properties, required = {}, []
    if isinstance(fields, list):
        for field in fields:
            if isinstance(field, str):
                properties[field] = {}; required.append(field)
            elif isinstance(field, dict) and isinstance(field.get("name"), str):
                name = field["name"]
                properties[name] = {key: value for key, value in field.items() if key not in {"name", "required"}}
                if field.get("required", True): required.append(name)
    elif isinstance(fields, dict):
        if "required" in fields and isinstance(fields["required"], list):
            required = fields["required"]
            properties = {name: {} for name in required}
        else:
            properties = fields
            required = list(fields)
    return {"type": "object", "properties": properties, "required": required,
            "additionalProperties": contract.get("additionalProperties", True) if isinstance(contract, dict) else True}


def check_schema(value: Any, schema: Any, report: dict[str, Any], path: str = "$") -> None:
    if schema is False:
        report["errors"].append(f"{path}: field forbidden by false schema"); return
    if isinstance(schema, str):
        schema = {"type": schema} if schema in {"null", "boolean", "number", "integer", "string", "object", "array"} else {}
    if not isinstance(schema, dict): return
    known = {"type", "properties", "required", "additionalProperties", "items", "enum", "description", "title", "$schema", "default", "examples"}
    for keyword in sorted(set(schema) - known):
        report["manual_checks"].append(f"{path}: unsupported schema constraint {keyword}")
    types = {"null": value is None, "boolean": isinstance(value, bool), "string": isinstance(value, str),
             "object": isinstance(value, dict), "array": isinstance(value, list),
             "number": isinstance(value, (int, float)) and not isinstance(value, bool),
             "integer": isinstance(value, int) and not isinstance(value, bool)}
    expected = schema.get("type")
    if expected is not None:
        allowed = expected if isinstance(expected, list) else [expected]
        if not any(types.get(t, False) for t in allowed):
            report["errors"].append(f"{path}: expected type {expected}"); return
    if "enum" in schema and not any(type(value) is type(item) and value == item for item in schema["enum"]):
        report["errors"].append(f"{path}: enum mismatch")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value: report["errors"].append(f"{path}: missing required field {key}")
        properties = schema.get("properties", {})
        for key, item in value.items():
            if key in properties: check_schema(item, properties[key], report, path + "." + key)
            elif "additionalProperties" in schema: check_schema(item, schema["additionalProperties"], report, path + "." + key)
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value): check_schema(item, schema["items"], report, f"{path}[{index}]")


def field_names_from_definitions(definitions: Any) -> list[str]:
    if isinstance(definitions, dict):
        return [str(name) for name in definitions]
    if isinstance(definitions, list):
        names = []
        for item in definitions:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                names.append(item["name"])
        return names
    return []


def contract_fields(contract: Any) -> tuple[list[str], str]:
    if isinstance(contract, (dict, list)):
        schema = delivery_schema(contract)
        return list(schema.get("required", [])), "required fields from original contract; JSON Schema optionality preserved"
    return [], "Unrecognized output_contract; inspect its requirements manually"


def has_explanation(node: dict[str, Any], result: dict[str, Any]) -> bool:
    if any(node.get(key) not in (None, "", [], {}) for key in EXPLANATION_KEYS):
        return True
    return any(result.get(key) not in (None, "", [], {}) for key in ("uncertainties", "uncertainty", "limitations"))


def location_components(location: str) -> list[str]:
    return [component.lower() for component in location.replace("[", ".").replace("]", "").split(".")]


def is_provenance_location(location: str) -> bool:
    components = location_components(location)
    leaf = components[-1] if components else ""
    return leaf in PROVENANCE_LEAF_KEYS or any(component in PROVENANCE_ANCESTORS for component in components[:-1])


def is_deliverable_location(location: str) -> bool:
    if is_provenance_location(location):
        return False
    return any(component in DELIVERY_LOCATION_HINTS for component in location_components(location))


def walk_paths(
    value: Any, result: dict[str, Any], prefix: str = "$"
) -> Iterator[tuple[dict[str, Any] | None, dict[str, Any] | None]]:
    """Yield available path records or unavailable final-artifact records."""
    if isinstance(value, dict):
        if value.get("available") is False and is_deliverable_location(prefix) and (
            any(key in value for key in PATH_KEYS) or not any(isinstance(child, (list, dict)) for child in value.values())
        ):
            references = [value[key] for key in PATH_KEYS if isinstance(value.get(key), str) and value[key].strip()]
            for reference in references or [None]:
                yield None, {
                    "json_location": prefix,
                    "reference": reference,
                    "has_explanation": has_explanation(value, result),
                }
            return
        for key, child in value.items():
            location = f"{prefix}.{key}"
            if key in PATH_KEYS or (key in ARTIFACT_SCALAR_FIELDS and isinstance(child, str)):
                if isinstance(child, str) and child.strip():
                    yield {"json_location": location, "reference": child.strip(), "empty_path": False}, None
                elif child is None or (isinstance(child, str) and not child.strip()):
                    if is_deliverable_location(prefix) or is_deliverable_location(location):
                        yield {"json_location": location, "reference": None, "empty_path": True}, None
                continue
            yield from walk_paths(child, result, location)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            location = f"{prefix}[{index}]"
            if isinstance(child, str) and child.strip() and location_components(prefix)[-1] in ARTIFACT_LIST_FIELDS:
                yield {"json_location": location, "reference": child.strip(), "empty_path": False}, None
            else:
                yield from walk_paths(child, result, location)


def resolve_reference(reference: str, output: Path) -> Path:
    candidate = Path(reference).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    return (output / candidate).resolve()


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def guard_report_target(path, output, case_path, result_path, build_path, result, required):
    if path.suffix.lower() != ".json":
        raise ValueError("validation report must use a .json path")
    if path in {case_path, result_path, build_path}:
        raise ValueError("report must not overwrite the case, result, or build report")
    if path.is_relative_to((output / "source").resolve()):
        raise ValueError("validation report must stay outside the delivered source tree")
    if build_path is not None and build_path.is_relative_to(output) and build_path.is_file():
        try:
            build = read_json(build_path)
        except (OSError, ValueError):
            build = {}
        if isinstance(build, dict) and isinstance(build.get("project"), str) and build["project"]:
            source = resolve_reference(build["project"], output)
            build_dir = resolve_reference(build["build_dir"], output) if isinstance(build.get("build_dir"), str) else None
            if path.is_relative_to(source) and (build_dir is None or not path.is_relative_to(build_dir)):
                raise ValueError("validation report must stay outside the hashed source tree")
    for available, unavailable in walk_paths(result, result):
        record = available or unavailable
        if record is None or not record.get("reference"):
            continue
        location = record["json_location"]
        if resolve_reference(record["reference"], output) == path and location_components(location)[1] != "validation_report":
            raise ValueError("validation report must not overwrite a referenced artifact")
    if any(resolve_reference(reference, output) == path for reference in required):
        raise ValueError("validation report must not overwrite a required artifact")
    if path.exists():
        try:
            prior = read_json(path)
        except (OSError, ValueError):
            prior = None
        if not (isinstance(prior, dict) and prior.get("scope") == VALIDATION_SCOPE
                and prior.get("case") == str(case_path) and prior.get("result") == str(result_path)):
            raise ValueError("validation report must not overwrite an existing unrelated file")


VALIDATION_SCOPE = "Contract, artifact-containment, and local path checks only; scientific and visual checks remain separate."


def verify_build(build_path, output, result, report):
    """Bind a completed result to current artifacts from the delivered tree."""
    if not build_path.is_relative_to(output):
        raise ValueError("build report must be inside the output directory")
    build = read_json(build_path)
    if not isinstance(build, dict):
        raise ValueError("build report must be a JSON object")
    verified = {"report": str(build_path), "status": build.get("status")}
    report["build_verification"] = verified
    declared_report = result.get("build_report")
    references = [declared_report] if isinstance(declared_report, str) else []
    if isinstance(declared_report, dict) and declared_report.get("available") is not False:
        references = [declared_report[key] for key in PATH_KEYS
                      if isinstance(declared_report.get(key), str) and declared_report[key].strip()]
    if any(resolve_reference(reference, output) != build_path for reference in references if reference.strip()):
        raise ValueError("result build_report differs from the report being verified")
    if build.get("status") != "success" or build.get("pdf_state") != "generated_by_successful_build":
        raise ValueError("build report does not record a successful PDF build")
    sources = build.get("source_auxiliary_state_files", [])
    retained_bibliography = bool(sources) and all(isinstance(path, str) and path.endswith(".bbl") for path in sources)
    if not build.get("clean_build_requested") or (build.get("auxiliary_state_reused") and not retained_bibliography):
        raise ValueError("build report does not record a clean build of the delivery")
    project = resolve_reference(build["project"], output)
    build_dir = resolve_reference(build["build_dir"], output)
    pdf = resolve_reference(build["pdf"], output)
    if not all(path.is_relative_to(output) for path in (project, build_dir, pdf)):
        raise ValueError("recorded build paths escape the output directory")
    if not project.is_dir() or not build_dir.is_dir() or not pdf.is_file() or not pdf.is_relative_to(build_dir):
        raise ValueError("recorded source or build output is missing or inconsistent")
    if file_hash(pdf) != build.get("pdf_sha256"):
        raise ValueError("current PDF hash differs from the successful build report")
    if not has_pdf_header(pdf):
        raise ValueError("compiled output lacks a PDF header")
    source_hash, source_count = tree_hash(project, build_dir)
    if source_hash != build.get("source_tree_sha256") or source_count != build.get("source_file_count"):
        raise ValueError("delivered source tree differs from the successful build report")
    declared_pdf = result.get("compiled_pdf")
    if isinstance(declared_pdf, dict):
        declared_pdf = declared_pdf.get("path") or declared_pdf.get("pdf_path") or declared_pdf.get("file")
    if isinstance(declared_pdf, str) and resolve_reference(declared_pdf, output) != pdf:
        raise ValueError("result compiled_pdf differs from the PDF in the build report")
    if isinstance(build.get("main"), str) and build["main"].strip():
        main = resolve_reference(build["main"], project)
        if not main.is_relative_to(project) or not main.is_file():
            raise ValueError("recorded root .tex file is missing or outside the delivered project")
        for key in ("main_artifact", "latex_source", "editable_project"):
            declared = result.get(key)
            if isinstance(declared, dict):
                declared = next((declared[name] for name in ("path", "file", "file_path", "source_path")
                                 if isinstance(declared.get(name), str)), None)
            if isinstance(declared, str) and declared.strip():
                candidate = resolve_reference(declared, output)
                if candidate.is_dir() and candidate != project:
                    raise ValueError(f"result {key} points to a different project from the build report")
                if candidate.suffix.lower() in {".tex", ".ltx"} and candidate != main:
                    raise ValueError(f"result {key} points to a different root .tex file from the build report")
        verified["compiled_root"] = str(main)
    verified.update({"pdf_sha256": build["pdf_sha256"], "source_tree_sha256": source_hash})
    verified["layout_review"] = build.get("layout_review", "not_recorded")


def main() -> int:
    args = parse_args()
    case_path = Path(args.case).expanduser().resolve()
    output = Path(args.output).expanduser().resolve()
    result_path = Path(args.result).expanduser().resolve()
    report_path = Path(args.report).expanduser().resolve()
    build_path = args.build_report.expanduser().resolve() if args.build_report else None
    report: dict[str, Any] = {
        "schema_version": 1,
        "valid": False,
        "scope": VALIDATION_SCOPE,
        "case": str(case_path),
        "result": str(result_path),
        "output": str(output),
        "expected_case_id": None,
        "actual_case_id": None,
        "field_detection": None,
        "required_fields": [],
        "missing_fields": [],
        "null_fields_in_completed_result": [],
        "checked_paths": [],
        "provenance_paths": [],
        "empty_artifact_paths": [],
        "missing_paths": [],
        "outside_output_paths": [],
        "unavailable_artifacts": [],
        "missing_required_outputs": [],
        "warnings": [],
        "errors": [],
        "manual_checks": [],
        "build_evidence": "unchecked",
    }

    result = {}
    try:
        result = read_json(result_path)
        case = read_json(case_path)
    except (OSError, UnicodeError, ValueError) as error:
        report["errors"].append(f"Could not read case or result JSON: {type(error).__name__}: {error}")
    try:
        guard_report_target(report_path, output, case_path, result_path, build_path,
                            result if isinstance(result, dict) else {}, args.require)
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    if report["errors"]:
        write_report(report_path, report)
        return 2

    if not isinstance(case, dict):
        report["errors"].append("case.json must contain a top-level object")
    if not isinstance(result, dict):
        report["errors"].append("result.json must contain a top-level object")
    if report["errors"]:
        write_report(report_path, report)
        return 1

    expected_case_id = case.get("case_id", case.get("id"))
    actual_case_id = result.get("case_id")
    report["expected_case_id"] = expected_case_id
    report["actual_case_id"] = actual_case_id
    if expected_case_id is None:
        report["warnings"].append("The case has no case_id or id field; verify identifier requirements manually")
    elif type(actual_case_id) is not type(expected_case_id) or actual_case_id != expected_case_id:
        report["errors"].append("result.json case_id does not match the original case")

    fields, detection = contract_fields(case.get("output_contract"))
    if args.harness_contract:
        fields = list(dict.fromkeys(fields + list(delivery_schema(case.get("output_contract")).get("properties", {}))))
    report["field_detection"] = detection
    report["required_fields"] = sorted(set(fields))
    if "case_id" not in report["required_fields"]:
        report["required_fields"].insert(0, "case_id")
    if "output_contract" not in case:
        report["warnings"].append("The case has no output_contract; all requested fields require manual verification")
    elif not fields:
        report["warnings"].append(detection)
    report["missing_fields"] = [name for name in report["required_fields"] if name not in result]
    if report["missing_fields"]:
        report["errors"].append("One or more required result fields are absent")
    if isinstance(case.get("output_contract"), (dict, list)):
        check_schema(result, delivery_schema(case["output_contract"]), report)

    status = result.get("status")
    completed = isinstance(status, str) and status.lower() in COMPLETED_STATUSES
    if build_path is not None:
        try:
            verify_build(build_path, output, result, report)
            report["build_evidence"] = "verified"
        except (OSError, ValueError, TypeError, KeyError) as error:
            report["build_evidence"] = "unverified"
            destination = report["errors"] if completed else report["warnings"]
            destination.append("Build verification: " + str(error))
    if completed:
        report["null_fields_in_completed_result"] = [
            name for name in report["required_fields"] if name in result and result[name] is None and name in ARTIFACT_SCALAR_FIELDS
        ]
        if report["null_fields_in_completed_result"]:
            report["errors"].append("A completed result cannot use null for required contract fields")

    if completed:
        for key in ARTIFACT_SCALAR_FIELDS:
            node = result.get(key)
            if not isinstance(node, dict) or node.get("available") is False:
                continue
            has_final_path = any(
                isinstance(node.get(path_key), str)
                and bool(node[path_key].strip())
                and is_deliverable_location(f"$.{key}.{path_key}")
                for path_key in PATH_KEYS
            )
            if not has_final_path:
                report["empty_artifact_paths"].append({"json_location": f"$.{key}", "reference": None})
        if report["empty_artifact_paths"]:
            report["errors"].append("A completed artifact object must contain a nonempty final artifact path")

    for available, unavailable in walk_paths(result, result):
        if unavailable is not None:
            report["unavailable_artifacts"].append(unavailable)
            if completed:
                report["errors"].append(f"Completed result contains an unavailable artifact at {unavailable['json_location']}")
            if not unavailable["has_explanation"]:
                report["errors"].append(f"Unavailable artifact lacks a reason/uncertainty at {unavailable['json_location']}")
            reference = unavailable.get("reference")
            if isinstance(reference, str) and reference.strip():
                resolved = resolve_reference(reference.strip(), output)
                checked = dict(unavailable, resolved=str(resolved), is_final_deliverable=True, available=False)
                report["checked_paths"].append(checked)
                if not resolved.is_relative_to(output):
                    report["outside_output_paths"].append(checked)
            continue
        if available is None:
            continue
        location = available["json_location"]
        reference = available["reference"]
        if available.get("empty_path"):
            report["empty_artifact_paths"].append(available)
            if completed:
                report["errors"].append(f"Completed result has an empty artifact path at {location}")
            continue
        resolved = resolve_reference(reference, output)
        provenance = is_provenance_location(location)
        final_deliverable = is_deliverable_location(location)
        checked = dict(available, resolved=str(resolved), is_final_deliverable=final_deliverable, exists=resolved.exists())
        if provenance:
            report["provenance_paths"].append(checked)
            continue
        report["checked_paths"].append(checked)
        if final_deliverable and not resolved.is_relative_to(output):
            report["outside_output_paths"].append(checked)
        if resolved == report_path:
            continue  # This validation report is written at the end of this run.
        if resolved.is_file() and resolved.stat().st_size == 0:
            report["errors"].append(f"Claimed available artifact is empty: {location}")
        if final_deliverable and reference.lower().endswith(".pdf") and resolved.is_dir():
            report["errors"].append(f"PDF artifact path refers to a directory: {location}")
        if not resolved.exists():
            report["missing_paths"].append({"json_location": location, "reference": reference})
    if report["outside_output_paths"]:
        report["errors"].append("One or more claimed final deliverables resolve outside the output directory")
    if report["missing_paths"]:
        report["errors"].append("One or more paths claimed as available artifacts do not exist")

    for relative in args.require:
        required_path = Path(relative)
        if required_path.is_absolute():
            report["errors"].append(f"--require expects a relative output path, received: {relative}")
            continue
        resolved = (output / required_path).resolve()
        if not resolved.is_relative_to(output):
            report["errors"].append(f"--require path escapes the output directory: {relative}")
            continue
        if not resolved.exists():
            report["missing_required_outputs"].append(relative)
    if report["missing_required_outputs"]:
        report["errors"].append("One or more explicitly required output paths do not exist")

    if "status" not in result:
        report["warnings"].append("No top-level status field; use the exact status representation required by the case")
    if not any(key in result for key in ("uncertainties", "uncertainty", "limitations")):
        report["warnings"].append("No explicit uncertainty/limitations field; confirm the case contract does not require one")

    # Duplicate error text can arise from multiple generic checks; retain one
    # message per distinct failure while the structured arrays keep every item.
    report["errors"] = list(dict.fromkeys(report["errors"]))
    report["valid"] = not report["errors"] and not report["manual_checks"]
    report["status"] = "failed" if report["errors"] else "manual_review_required" if report["manual_checks"] else "passed"
    write_report(report_path, report)
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
