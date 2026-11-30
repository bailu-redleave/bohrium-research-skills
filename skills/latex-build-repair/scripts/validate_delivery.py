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

from latex_build import file_hash, probe_pdf, tree_hash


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
ARTIFACT_COLLECTIONS = {"artifact", "artifacts", "deliverable", "deliverables", "preview", "previews"}
PARTIAL_STATUSES = {"partial", "blocked", "failed", "error", "timed_out", "pending", "in_progress"}
COMPLETED_STATUSES = {"complete", "completed", "success", "succeeded"}
SCHEMA_TYPES = {"null", "boolean", "number", "integer", "string", "object", "array"}
EXPLANATION_KEYS = ("reason", "error", "failure", "diagnostic", "uncertainty", "message", "description")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="Original case.json")
    parser.add_argument("--output", required=True, help="Root directory for relative output artifact paths")
    parser.add_argument("--result", required=True, help="Delivered result.json")
    parser.add_argument("--report", required=True, help="Path for this JSON validation report")
    parser.add_argument("--harness-contract", action="store_true", help="Retain all original top-level fields under the Bohrium runtime contract")
    parser.add_argument("--build-report", type=Path, help="Verify the claimed compile against the current PDF and delivered source tree")
    parser.add_argument("--review-kind", choices=("pdf-to-latex", "template-migration"), help="Check task-specific content and visual review")
    parser.add_argument("--review-report", type=Path, help="Content and visual review bound to the clean build")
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


def normalize_schema(schema: Any) -> Any:
    if isinstance(schema, str) and schema in SCHEMA_TYPES:
        return {"type": schema}
    return schema


def json_equal(left: Any, right: Any) -> bool:
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(json_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    return left == right


def check_schema(value: Any, schema: Any, report: dict[str, Any], path: str = "$") -> None:
    schema = normalize_schema(schema)
    if schema is False:
        report["errors"].append(f"{path}: field forbidden by false schema"); return
    if schema is True:
        return
    if not isinstance(schema, dict):
        report["manual_checks"].append(f"{path}: unsupported schema definition")
        return
    known = {"type", "properties", "required", "additionalProperties", "items", "enum", "description", "title", "$schema", "default", "examples"}
    for keyword in sorted(set(schema) - known):
        report["manual_checks"].append(f"{path}: unsupported schema constraint {keyword}")
    types = {"null": value is None, "boolean": isinstance(value, bool), "string": isinstance(value, str),
             "object": isinstance(value, dict), "array": isinstance(value, list),
             "number": isinstance(value, (int, float)) and not isinstance(value, bool),
             "integer": type(value) is int or (type(value) is float and value.is_integer())}
    expected = schema.get("type")
    if expected is not None:
        allowed = expected if isinstance(expected, list) else [expected]
        if not allowed or any(not isinstance(t, str) or t not in SCHEMA_TYPES for t in allowed):
            report["manual_checks"].append(f"{path}: unsupported type declaration")
        elif not any(types[t] for t in allowed):
            report["errors"].append(f"{path}: expected type {expected}"); return
    if "enum" in schema:
        if not isinstance(schema["enum"], list) or not schema["enum"]:
            report["manual_checks"].append(f"{path}: unsupported enum declaration")
        elif not any(json_equal(value, item) for item in schema["enum"]):
            report["errors"].append(f"{path}: enum mismatch")
    if isinstance(value, dict):
        required = schema.get("required", [])
        properties = schema.get("properties", {})
        if not isinstance(required, list) or any(not isinstance(key, str) for key in required) or not isinstance(properties, dict):
            report["manual_checks"].append(f"{path}: unsupported object schema")
            return
        for key in required:
            if key not in value: report["errors"].append(f"{path}: missing required field {key}")
        for key, item in value.items():
            if key in properties: check_schema(item, properties[key], report, path + "." + key)
            elif "additionalProperties" in schema: check_schema(item, schema["additionalProperties"], report, path + "." + key)
    if isinstance(value, list) and "items" in schema:
        if isinstance(schema["items"], list):
            report["manual_checks"].append(f"{path}: tuple items need a draft-aware JSON Schema check")
            return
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
        required = schema.get("required", [])
        if isinstance(required, list) and all(isinstance(key, str) for key in required):
            return required, "required fields from original contract; JSON Schema optionality preserved"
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
        unavailable = (value.get("available") is False and is_deliverable_location(prefix)
                       and (any(key in value for key in PATH_KEYS) or not any(
                           isinstance(child, (list, dict)) for child in value.values())))
        if unavailable:
            yield None, {"json_location": prefix, "has_explanation": has_explanation(value, result)}
        for key, child in value.items():
            location = f"{prefix}.{key}"
            if key in PATH_KEYS or (key in ARTIFACT_SCALAR_FIELDS and isinstance(child, str)):
                if isinstance(child, str) and child.strip():
                    yield {"json_location": location, "reference": child.strip(), "available": not unavailable}, None
                elif child is None or (isinstance(child, str) and not child.strip()):
                    if is_deliverable_location(prefix) or is_deliverable_location(location):
                        yield {"json_location": location, "reference": None, "empty_path": True}, None
                else:
                    yield {"json_location": location, "invalid_path": True}, None
                continue
            if key in ARTIFACT_COLLECTIONS:
                yield from walk_artifact_collection(child, result, location)
                continue
            yield from walk_paths(child, result, location)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_paths(child, result, f"{prefix}[{index}]")


def walk_artifact_collection(value, result, location):
    if value is None or value == "":
        yield {"json_location": location, "reference": None, "empty_path": True}, None
    elif isinstance(value, str) and value.strip():
        yield {"json_location": location, "reference": value.strip()}, None
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_artifact_collection(child, result, f"{location}[{index}]")
    elif isinstance(value, dict):
        if any(key in value for key in PATH_KEYS) or "available" in value:
            yield from walk_paths(value, result, location)
        else:
            for key, child in value.items():
                yield from walk_artifact_collection(child, result, f"{location}.{key}")
    else:
        yield {"json_location": location, "invalid_path": True}, None


def resolve_reference(reference: str, output: Path) -> Path:
    candidate = Path(reference).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    return (output / candidate).resolve()


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as handle:
        temporary = Path(handle.name)
        try:
            json.dump(report, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        finally:
            handle.close()
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def artifact_references(value, keys=PATH_KEYS):
    if isinstance(value, str) and value.strip():
        return [value]
    if isinstance(value, dict) and value.get("available") is not False:
        return [value[key] for key in keys if isinstance(value.get(key), str) and value[key].strip()]
    return []

def verify_build(build_path, output, result, report, completed):
    """Check integrity for any supplied report and success evidence for completed builds."""
    if not build_path.is_relative_to(output):
        raise ValueError("build report must be inside the output directory")
    build = read_json(build_path)
    if not isinstance(build, dict):
        raise ValueError("build report must be a JSON object")
    verified = {"report": str(build_path), "status": build.get("status")}
    report["build_verification"] = verified
    if any(resolve_reference(path, output) != build_path for path in artifact_references(result.get("build_report"))):
        raise ValueError("result build_report differs from the report being verified")
    success = build.get("status") == "success"
    if not success and (completed or artifact_references(result.get("compiled_pdf"))):
        raise ValueError("build report does not record a successful PDF build")
    if build.get("status") not in {"success", "failed", "blocked", "timed_out"}:
        raise ValueError("build report has an invalid state")
    sources = build.get("source_auxiliary_state_files", [])
    retained_bibliography = bool(sources) and all(isinstance(path, str) and path.endswith(".bbl") for path in sources)
    if success and (not build.get("clean_build_requested") or (build.get("auxiliary_state_reused") and not retained_bibliography)):
        raise ValueError("build report does not record a clean build of the delivery")
    project = resolve_reference(build["project"], output)
    build_dir = resolve_reference(build["build_dir"], output)
    pdf = resolve_reference(build["pdf"], output) if build.get("pdf") else None
    if not all(path.is_relative_to(output) for path in (project, build_dir, pdf) if path is not None):
        raise ValueError("recorded build paths escape the output directory")
    if not project.is_dir() or not build_dir.is_dir() or (pdf is not None and
            (not pdf.is_file() or not pdf.is_relative_to(build_dir))):
        raise ValueError("recorded source or build output is missing or inconsistent")
    if pdf is not None and file_hash(pdf) != build.get("pdf_sha256"):
        raise ValueError("current PDF hash differs from the successful build report")
    source_hash = None
    if success or build.get("source_tree_sha256") is not None:
        source_hash, source_count = tree_hash(project, build_dir)
        if source_hash != build.get("source_tree_sha256") or source_count != build.get("source_file_count"):
            raise ValueError("delivered source tree differs from the successful build report")
    if any(resolve_reference(path, output) != pdf for path in artifact_references(result.get("compiled_pdf"))):
        raise ValueError("result compiled_pdf differs from the PDF in the build report")
    if success:
        commands = build.get("commands")
        if (pdf is None or build.get("pdf_state") != "generated_by_successful_build"
                or build.get("final_error_count") != 0 or build.get("outcome_error_count") != 0
                or build.get("rerun_required_at_exit") is not False or not build.get("convergence_reason")
                or not isinstance(commands, list) or not commands
                or not any(isinstance(command, dict) and command.get("exit_code") == 0 and
                           command.get("argv") and
                           (command.get("stage") == "tectonic" or "-pass-" in str(command.get("stage")))
                           for command in commands)):
            raise ValueError("build report lacks clean command, diagnostic or convergence evidence")
        page_count = probe_pdf(pdf)
        if page_count != build.get("pdf_pages"):
            raise ValueError("PDF page count differs from the build report")
        verified["pdf_pages"] = page_count
        if not isinstance(build.get("main"), str) or not build["main"].strip():
            raise ValueError("build report is missing the compiled root")
    if isinstance(build.get("main"), str) and build["main"].strip():
        main = resolve_reference(build["main"], project)
        if not main.is_relative_to(project) or not main.is_file() or main.suffix.lower() not in {".tex", ".ltx"}:
            raise ValueError("recorded root .tex file is missing or outside the delivered project")
        for key in ("main_artifact", "latex_source", "editable_project"):
            for declared in artifact_references(result.get(key)):
                candidate = resolve_reference(declared, output)
                allowed = {project} if key == "editable_project" else {main, project} if key == "main_artifact" else {main}
                if candidate not in allowed:
                    raise ValueError(f"result {key} points to a different root .tex file from the build report")
        verified["compiled_root"] = str(main)
    verified.update({"pdf_sha256": build.get("pdf_sha256"), "source_tree_sha256": source_hash})


def verify_review(path, kind, output, case_id, build):
    if not path.is_relative_to(output) or path.suffix.lower() != ".json":
        raise ValueError("review report must be a JSON file inside output")
    evidence = read_json(path)
    if (not isinstance(evidence, dict) or evidence.get("kind") != kind
            or type(evidence.get("case_id")) is not type(case_id) or evidence.get("case_id") != case_id):
        raise ValueError("review report must match task kind and case_id")
    if not build or not build.get("pdf_pages") or any(
            not build.get(key) or evidence.get(key) != build[key] for key in ("source_tree_sha256", "pdf_sha256")):
        raise ValueError("review report must bind to the verified source and PDF hashes")
    if evidence.get("unchecked_required") != []:
        raise ValueError("review still has unchecked required content or layout")
    content = evidence.get("content")
    if not isinstance(content, dict):
        raise ValueError("review must provide content mapping")
    for category in ("sections", "equations", "tables", "figures", "citations"):
        check = content.get(category)
        if not isinstance(check, dict):
            raise ValueError(f"review lacks {category} coverage")
        outcome = check.get("status")
        if (outcome == "not_applicable" and category != "sections" and
                isinstance(check.get("reason"), str) and check["reason"].strip()):
            continue
        if outcome != "checked" or not isinstance(check.get("samples"), list) or not check["samples"]:
            raise ValueError(f"review must give checked {category} samples or an applicable reason")
        for row in check["samples"]:
            if not isinstance(row, dict) or any(
                    not isinstance(row.get(key), str) or not row[key].strip()
                    for key in ("source", "target", "observation")):
                raise ValueError(f"review {category} samples need source, target and observation")
    visual = evidence.get("visual")
    if not isinstance(visual, list) or not visual:
        raise ValueError("review must record rendered-page checks")
    for page in visual:
        if (not isinstance(page, dict) or type(page.get("page")) is not int
                or not 1 <= page["page"] <= build["pdf_pages"] or page.get("status") != "checked"
                or not isinstance(page.get("observation"), str) or not page["observation"].strip()):
            raise ValueError("rendered-page check needs a valid page and recorded observation")
        image = resolve_reference(page["image"], output)
        if not image.is_relative_to(output) or not image.is_file():
            raise ValueError("rendered-page evidence is absent or outside output")
        with image.open("rb") as handle:
            if handle.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError("rendered-page evidence must be a PNG")


def assert_report_target(path, output, case_path, result_path, build_path, review_path, result, required):
    if path.suffix.lower() != ".json" or path.parent not in {output, output / "build"}:
        raise ValueError("validation report must be a .json file in the output root or output/build")
    if path in {case_path, result_path, build_path, review_path}:
        raise ValueError("validation report must not overwrite input, result, review or build evidence")
    if build_path is not None and build_path.is_relative_to(output) and build_path.is_file():
        try:
            build = read_json(build_path)
        except (ValueError, OSError):
            build = None
        project = build.get("project") if isinstance(build, dict) else None
        if isinstance(project, str) and project.strip() and path.is_relative_to(resolve_reference(project, output)):
            raise ValueError("validation report must stay outside the hashed source tree")
    for available, _ in walk_paths(result, result):
        reference = available.get("reference") if available else None
        if not reference:
            continue
        resolved = resolve_reference(reference, output)
        location = available["json_location"]
        if ((resolved == path and location_components(location)[1] != "validation_report") or
                (resolved.is_dir() and path.is_relative_to(resolved))):
            raise ValueError("validation report must not overwrite or modify a referenced artifact")
    if any(path == resolve_reference(reference, output) for reference in required):
        raise ValueError("validation report must not overwrite a required artifact")
    if path.exists():
        prior = read_json(path)
        if (not isinstance(prior, dict) or prior.get("report_type") != "latex-delivery-validation"
                or prior.get("case") != str(case_path) or prior.get("result") != str(result_path)):
            raise ValueError("validation report must not overwrite an existing unrelated file")


def main() -> int:
    args = parse_args()
    case_path = Path(args.case).expanduser().resolve()
    output = Path(args.output).expanduser().resolve()
    result_path = Path(args.result).expanduser().resolve()
    report_path = Path(args.report).expanduser().resolve()
    build_path = args.build_report.expanduser().resolve() if args.build_report else None
    review_path = args.review_report.expanduser().resolve() if args.review_report else None
    if result_path != output / "result.json":
        print("ERROR: --result must point to result.json directly under --output", file=sys.stderr)
        return 2
    report: dict[str, Any] = {
        "schema_version": 1,
        "report_type": "latex-delivery-validation",
        "valid": False,
        "scope": "Contract, artifact-containment, and local path checks only; scientific and visual checks remain separate.",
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
    }

    case, result = {}, {}
    try:
        case = read_json(case_path)
        result = read_json(result_path)
    except (OSError, UnicodeError, ValueError) as error:
        report["errors"].append(f"Could not read case or result JSON: {type(error).__name__}: {error}")
    declared_builds = artifact_references(result.get("build_report")) if isinstance(result, dict) else []
    if build_path is None and declared_builds:
        build_path = resolve_reference(declared_builds[0], output)
    if build_path is None and isinstance(result, dict) and artifact_references(result.get("compiled_pdf")):
        default_build = output / "build" / "build-report.json"
        if default_build.is_file():
            build_path = default_build.resolve()
    try:
        assert_report_target(report_path, output, case_path, result_path, build_path, review_path,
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
    if not isinstance(case.get("output_contract"), (dict, list)) or not delivery_schema(case["output_contract"]).get("properties"):
        report["manual_checks"].append("No recognized output contract; verify the case requirements in task.md")
    report["missing_fields"] = [name for name in report["required_fields"] if name not in result]
    if report["missing_fields"]:
        report["errors"].append("One or more required result fields are absent")
    if isinstance(case.get("output_contract"), (dict, list)):
        check_schema(result, delivery_schema(case["output_contract"]), report)

    status = result.get("status")
    status = status.lower() if isinstance(status, str) else None
    completed = status in COMPLETED_STATUSES
    if status not in COMPLETED_STATUSES | PARTIAL_STATUSES:
        report["manual_checks"].append("Verify the missing or unrecognized status against the case contract")
    if build_path is not None:
        try:
            verify_build(build_path, output, result, report, completed)
        except (OSError, ValueError, TypeError, KeyError) as error:
            report["errors"].append("Build verification: " + str(error))
    elif artifact_references(result.get("compiled_pdf")):
        report["errors"].append("A claimed compiled PDF requires its clean build report")
    if completed and (args.review_kind or review_path):
        try:
            if not args.review_kind or review_path is None:
                raise ValueError("completed migration or reconstruction needs --review-kind and --review-report")
            verify_review(review_path, args.review_kind, output, actual_case_id, report.get("build_verification"))
            report["review_verification"] = str(review_path)
        except (OSError, ValueError, TypeError, KeyError) as error:
            report["errors"].append("Content and visual review: " + str(error))
    if completed:
        for key in report["required_fields"]:
            if key in ARTIFACT_COLLECTIONS and result.get(key) in ([], {}, None, ""):
                report["errors"].append(f"Completed result needs a nonempty artifact collection at $.{key}")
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
            continue
        if available is None:
            continue
        location = available["json_location"]
        if available.get("invalid_path"):
            if not is_provenance_location(location):
                report["errors"].append(f"Artifact location requires a valid path at {location}")
            continue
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
        if available.get("available") is False:
            continue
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
