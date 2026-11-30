#!/usr/bin/env python3
"""One-shot LaTeX project & toolchain inspector and early result.json initializer.

Standard library only. Scans input sources, detects TeX root/engine/bibliography/packages,
probes installed TeX/PDF tools, and writes a non-overwriting early partial result.json
preserving case_id and every declared output_contract field.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Any

from latex_build import (
    bibliography_backend,
    dependency_closure,
    locate_root,
    package_declarations,
    read_sources,
    relative_display,
    select_engine,
    strip_tex_comments,
    write_json,
)
from validate_delivery import delivery_schema, normalize_schema, read_json



CLS_RE = re.compile(r"\\documentclass(?:\s*\[[^]]*\])?\s*\{([^{}]+)\}")
TOOLS = ("pdflatex", "xelatex", "lualatex", "tectonic", "biber", "bibtex", "bibtex8",
         "makeindex", "makeglossaries", "pdfinfo", "pdftotext", "pdftoppm")


def default_value_for_schema(prop: Any) -> Any:
    prop = normalize_schema(prop)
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


def build_early_result(case: dict[str, Any]) -> dict[str, Any]:
    case_id = case.get("case_id", case.get("id"))
    contract = case.get("output_contract")
    result: dict[str, Any] = {}
    if case_id is not None:
        result["case_id"] = case_id
    if isinstance(contract, (dict, list)):
        schema = delivery_schema(contract)
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        if isinstance(props, dict):
            for key, prop in props.items():
                if key == "case_id":
                    continue
                if key == "status":
                    enum = prop.get("enum") if isinstance(prop, dict) else None
                    if isinstance(enum, list) and enum:
                        result[key] = next((v for v in ("partial", "in_progress", "pending") if v in enum), None)
                    else:
                        result[key] = "partial"
                else:
                    result[key] = default_value_for_schema(prop)
        for req in schema.get("required", []) if isinstance(schema, dict) else []:
            if req not in result:
                result[req] = "partial" if req == "status" else None
        if schema.get("additionalProperties") is not False:
            result.setdefault("status", "partial")
            result.setdefault("uncertainties", ["Early bootstrap checkpoint; inspection and compilation in progress."])
    else:
        result.setdefault("status", "partial")
        result.setdefault("uncertainties", ["Early bootstrap checkpoint; inspection and compilation in progress."])
    return result


def inspect_project(project_dir: Path) -> dict[str, Any]:
    dummy_build = project_dir / "__nonexistent_build__"
    sources = read_sources(project_dir, dummy_build)
    inventory = []
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__", ".idea", ".vscode"})
        for name in sorted(files):
            p = Path(root) / name
            inventory.append({
                "path": relative_display(p, project_dir),
                "suffix": p.suffix.lower(),
                "size_bytes": p.stat().st_size,
            })

    root_tex: str | None = None
    root_error: str | None = None
    engine: str | None = None
    engine_reason: str | None = None
    bib_backend: str | None = None
    packages: list[str] = []
    classes: list[str] = []

    try:
        main_path = locate_root(project_dir, sources, None)
        root_tex = relative_display(main_path, project_dir)
        closure = dependency_closure(main_path, project_dir, sources)
        engine, engine_reason = select_engine(main_path, closure, "auto")
        bib_backend = bibliography_backend(closure)
        joined = "\n".join(strip_tex_comments(t) for t in closure.values())
        cls_set: list[str] = []
        for m in CLS_RE.finditer(joined):
            name = m.group(1).strip()
            if name and name not in cls_set:
                cls_set.append(name)
        classes = cls_set
        packages = list(dict.fromkeys(name for name, _ in package_declarations(joined) if name))
    except ValueError as exc:
        root_error = str(exc)

    return {
        "file_count": len(inventory),
        "files": inventory[:200],
        "tex_root": root_tex,
        "tex_root_note": root_error,
        "recommended_engine": engine,
        "engine_reason": engine_reason,
        "bibliography_backend": bib_backend,
        "document_classes": classes,
        "packages": packages,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, help="Optional case.json to initialize early partial result.json")
    parser.add_argument("--input", required=True, type=Path, help="Input directory or LaTeX project directory")
    parser.add_argument("--work", required=True, type=Path, help="Working directory for inspection report")
    parser.add_argument("--output", required=True, type=Path, help="Output directory for early partial result.json")
    args = parser.parse_args(argv)

    input_dir = args.input.expanduser().resolve()
    work_dir = args.work.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not input_dir.is_dir():
        parser.error("--input must be an existing directory")
    tools = {name: bool(shutil.which(name)) for name in TOOLS}
    project_info = inspect_project(input_dir)
    project_info["recommended_engine_available"] = tools.get(project_info["recommended_engine"], False)

    checkpoint_status = "skipped_no_case"
    case_id = None
    if args.case and args.case.expanduser().is_file():
        case_data = read_json(args.case.expanduser().resolve())
        if isinstance(case_data, dict):
            case_id = case_data.get("case_id", case_data.get("id"))
            result_path = output_dir / "result.json"
            try:
                payload = json.dumps(build_early_result(case_data), indent=2, ensure_ascii=False) + "\n"
                with result_path.open("x", encoding="utf-8") as handle:
                    handle.write(payload)
                checkpoint_status = "created_partial"
            except FileExistsError:
                try:
                    if not result_path.is_file() or result_path.is_symlink():
                        raise ValueError("expected a regular result.json file")
                    existing = read_json(result_path)
                    if (not isinstance(existing, dict) or case_id is None
                            or type(existing.get("case_id")) is not type(case_id)
                            or existing.get("case_id") != case_id):
                        raise ValueError("result.json case_id does not match")
                    checkpoint_status = "preserved_existing"
                except (OSError, ValueError) as error:
                    checkpoint_status = "invalid_existing"
                    checkpoint_error = str(error)

    summary = {
        "case_id": case_id,
        "input_dir": str(input_dir),
        "available_tools": tools,
        "project": project_info,
        "result_checkpoint": checkpoint_status,
    }
    if checkpoint_status == "invalid_existing":
        summary["result_checkpoint_error"] = checkpoint_error
    report_path = work_dir / "project-inspection.json"
    write_json(report_path, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 2 if checkpoint_status == "invalid_existing" else 0


if __name__ == "__main__":
    sys.exit(main())
