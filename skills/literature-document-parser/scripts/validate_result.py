#!/usr/bin/env python3
"""Initialize early result.json checkpoints and validate parsed PDF deliveries.

Standard library only. Supports:
  - init: inventory PDFs in --input with SHA-256 and write a non-overwriting early partial result.json.
  - check: validate strict JSON, case_id, original output_contract fields (--harness-contract),
           artifact path containment/existence, and physical PDF page bounds against document.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any


PATH_KEYS = {
    "path", "file", "file_path", "artifact_path", "document_path",
    "output_path", "report_path", "parsed_path", "markdown_path", "main_artifact", "preview",
}
PAGE_KEYS = {"pdf_page", "page", "page_number"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_strict_json(path: Path) -> Any:
    def no_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"Duplicate JSON key: {k}")
            obj[k] = v
        return obj

    def reject_const(val: str) -> Any:
        raise ValueError(f"Non-finite JSON constant: {val}")

    def finite_float(val: str) -> float:
        num = float(val)
        if not math.isfinite(num):
            raise ValueError(f"Non-finite JSON number: {val}")
        return num

    with path.open("r", encoding="utf-8-sig") as fh:
        return json.load(fh, object_pairs_hook=no_dups, parse_constant=reject_const, parse_float=finite_float)


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def extract_schema(contract: Any) -> dict[str, Any]:
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        return extract_schema(contract["schema"])
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        return contract
    fields = contract.get("fields", contract) if isinstance(contract, dict) else contract
    props: dict[str, Any] = {}
    req: list[str] = []
    if isinstance(fields, list):
        for item in fields:
            if isinstance(item, str):
                props[item] = {}
                req.append(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                name = item["name"]
                props[name] = {k: v for k, v in item.items() if k not in {"name", "required"}}
                if item.get("required", True):
                    req.append(name)
    elif isinstance(fields, dict):
        if isinstance(fields.get("required"), list):
            req = list(fields["required"])
            props = {name: {} for name in req}
        else:
            props = dict(fields)
            req = list(fields.keys())
    return {
        "type": "object",
        "properties": props,
        "required": req,
        "additionalProperties": contract.get("additionalProperties", True) if isinstance(contract, dict) else True,
    }


def placeholder_for_prop(key: str, prop: Any) -> Any:
    if key == "status":
        enum = prop.get("enum") if isinstance(prop, dict) else None
        if isinstance(enum, list) and enum:
            return next((v for v in ("partial", "in_progress", "unreadable") if v in enum), enum[0])
        return "partial"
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
            return prop["enum"][0]
        return ""
    return None


def cmd_init(args: argparse.Namespace) -> int:
    case = read_strict_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case.json must contain a JSON object")
    case_id = case.get("case_id", case.get("id"))
    input_dir = args.input.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    pdfs = []
    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.suffix.lower() == ".pdf" and p.is_file() and not p.is_symlink():
                pdfs.append({
                    "path": str(p),
                    "relative_path": p.relative_to(input_dir).as_posix(),
                    "size_bytes": p.stat().st_size,
                    "sha256": sha256_file(p),
                })

    schema = extract_schema(case.get("output_contract"))
    result: dict[str, Any] = {}
    if case_id is not None:
        result["case_id"] = case_id
    for key, prop in schema.get("properties", {}).items():
        if key != "case_id":
            result[key] = placeholder_for_prop(key, prop)
    for req in schema.get("required", []):
        if req not in result:
            result[req] = "partial" if req == "status" else None
    if schema.get("additionalProperties") is not False:
        result.setdefault("status", "partial")
        result.setdefault("sources", [{"file_name": Path(x["path"]).name, "sha256": x["sha256"]} for x in pdfs])
        result.setdefault("uncertainty", ["Initial checkpoint created before PDF parsing and visual review."])

    result_path = output_dir / "result.json"
    if result_path.exists():
        checkpoint = "preserved_existing"
    else:
        write_json_atomic(result_path, result)
        checkpoint = "created_partial"

    summary = {
        "case_id": case_id,
        "pdf_count": len(pdfs),
        "pdfs": pdfs,
        "contract_fields": list(schema.get("properties", {}).keys()),
        "result_checkpoint": checkpoint,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def walk_check(value: Any, output_dir: Path, valid_pages: set[int] | None, errors: list[str], checked_paths: list[str], checked_pages: list[int], prefix: str = "$") -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            loc = f"{prefix}.{k}"
            if k in PATH_KEYS and isinstance(v, str) and v.strip():
                if not any(seg in loc.lower() for seg in ("source", "input", "original")):
                    cand = Path(v.strip())
                    resolved = cand.resolve() if cand.is_absolute() else (output_dir / cand).resolve()
                    checked_paths.append(v.strip())
                    try:
                        resolved.relative_to(output_dir)
                    except ValueError:
                        errors.append(f"{loc}: artifact path escapes output directory: {v}")
                        continue
                    if not resolved.exists():
                        errors.append(f"{loc}: referenced artifact does not exist: {v}")
            elif k in PAGE_KEYS and v is not None:
                if type(v) is not int:
                    errors.append(f"{loc}: PDF physical page must be an integer")
                    continue
                checked_pages.append(v)
                if v < 1:
                    errors.append(f"{loc}: PDF physical page must be >= 1, got {v}")
                elif valid_pages is not None and v not in valid_pages:
                    errors.append(f"{loc}: PDF page {v} is outside parsed document pages {sorted(valid_pages)[:10]}")
            else:
                walk_check(v, output_dir, valid_pages, errors, checked_paths, checked_pages, loc)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            walk_check(item, output_dir, valid_pages, errors, checked_paths, checked_pages, f"{prefix}[{idx}]")


def cmd_check(args: argparse.Namespace) -> int:
    case = read_strict_json(args.case)
    result = read_strict_json(args.result)
    if not isinstance(case, dict) or not isinstance(result, dict):
        raise ValueError("case.json and result.json must be JSON objects")

    output_dir = args.output_dir.expanduser().resolve()
    errors: list[str] = []
    warnings: list[str] = []

    expected_id = case.get("case_id", case.get("id"))
    actual_id = result.get("case_id")
    if expected_id is not None and (type(actual_id) is not type(expected_id) or actual_id != expected_id):
        errors.append(f"case_id mismatch: expected {expected_id!r}, got {actual_id!r}")

    schema = extract_schema(case.get("output_contract"))
    required = list(schema.get("required", []))
    if args.harness_contract:
        required = list(dict.fromkeys(required + list(schema.get("properties", {}).keys())))
    missing = [f for f in required if f not in result]
    if missing:
        errors.append(f"Missing required contract fields: {missing}")

    if schema.get("additionalProperties") is False:
        allowed = set(schema.get("properties", {}).keys()) | {"case_id"}
        extra = sorted(set(result.keys()) - allowed)
        if extra:
            errors.append(f"Unexpected fields forbidden by closed contract: {extra}")

    valid_pages: set[int] | None = None
    if args.document:
        doc = read_strict_json(args.document)
        if not isinstance(doc, dict) or not isinstance(doc.get("pages"), list) or not doc["pages"]:
            raise ValueError("--document must contain a nonempty parsed page list")
        pages = [p.get("page") for p in doc["pages"] if isinstance(p, dict)]
        if len(pages) != len(doc["pages"]) or any(type(p) is not int or p < 1 for p in pages) or len(set(pages)) != len(pages):
            raise ValueError("parsed page IDs must be distinct positive integers")
        valid_pages = set(pages)
        if args.source_pdf and doc.get("source", {}).get("sha256") != sha256_file(args.source_pdf):
            errors.append("source PDF SHA-256 differs from the parsed document index")
    elif args.source_pdf:
        raise ValueError("--source-pdf needs --document")

    checked_paths: list[str] = []
    checked_pages: list[int] = []
    walk_check(result, output_dir, valid_pages, errors, checked_paths, checked_pages)

    if not checked_pages and valid_pages is not None:
        warnings.append("No integer pdf_page/page fields found in result.json; verify evidence page anchors manually.")

    report = {
        "schema_version": "1.0",
        "valid": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "case_id": actual_id,
        "required_fields": required,
        "missing_fields": missing,
        "checked_artifact_count": len(checked_paths),
        "checked_page_count": len(checked_pages),
        "errors": errors,
        "warnings": warnings,
    }
    if args.report:
        report_path = args.report.expanduser().resolve()
        inputs = {p.resolve() for p in (args.case, args.result, args.document, args.source_pdf) if p is not None}
        if report_path in inputs:
            raise ValueError("--report must not overwrite an input")
        write_json_atomic(report_path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Inventory PDFs and write non-overwriting early partial result.json")
    p_init.add_argument("--case", required=True, type=Path)
    p_init.add_argument("--input", required=True, type=Path)
    p_init.add_argument("--output", required=True, type=Path)
    p_init.set_defaults(func=cmd_init)

    p_check = sub.add_parser("check", help="Validate result.json contract, artifacts, and PDF page bounds")
    p_check.add_argument("--case", required=True, type=Path)
    p_check.add_argument("--result", required=True, type=Path)
    p_check.add_argument("--output-dir", required=True, type=Path)
    p_check.add_argument("--document", type=Path, help="Optional parsed document.json to verify physical page bounds")
    p_check.add_argument("--source-pdf", type=Path, help="Verify document.json belongs to this original PDF")
    p_check.add_argument("--report", type=Path, help="Optional path to save JSON validation report")
    p_check.add_argument("--harness-contract", action="store_true", help="Require every declared top-level contract field")
    p_check.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"validate_result error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
