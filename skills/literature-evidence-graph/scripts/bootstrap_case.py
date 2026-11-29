#!/usr/bin/env python3
"""One-command case bootstrap for literature-evidence-graph.

Runs material_index.py to build /app/work/material-index.json and writes a non-overwriting
early partial /app/output/result.json preserving case_id and every declared output_contract field.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def _read_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def _write_json_atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(str(tmp), str(path))


def _schema_props(contract):
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        return _schema_props(contract["schema"])
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        return contract["properties"], list(contract.get("required", [])), contract.get("additionalProperties", True)
    fields = contract.get("fields", contract) if isinstance(contract, dict) else contract
    props, req = {}, []
    if isinstance(fields, list):
        for item in fields:
            if isinstance(item, str):
                props[item] = {}
                req.append(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                props[item["name"]] = {k: v for k, v in item.items() if k not in ("name", "required")}
                if item.get("required", True):
                    req.append(item["name"])
    elif isinstance(fields, dict):
        props = dict(fields)
        req = list(fields.keys())
    return props, req, contract.get("additionalProperties", True) if isinstance(contract, dict) else True


def _placeholder(key, prop):
    if key == "status":
        enum = prop.get("enum") if isinstance(prop, dict) else None
        if isinstance(enum, list) and enum:
            return next((v for v in ("partial", "in_progress", "pending") if v in enum), None)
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
        enum = prop.get("enum")
        return None if isinstance(enum, list) and enum else ""
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--material", action="append", type=Path, default=[],
                        help="Explicit material JSON path for nonstandard filenames; repeat for multiple papers")
    args = parser.parse_args(argv)

    case = _read_json(args.case)
    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    work_dir = args.work.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    index_path = work_dir / "material-index.json"
    indexer = Path(__file__).resolve().parent / "material_index.py"
    command = [sys.executable, "-B", str(indexer), "--input", str(args.input), "--output", str(index_path)]
    for material in args.material:
        command.extend(["--material", str(material)])
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    index_data = _read_json(index_path) if index_path.is_file() else {}
    sources_summary = []
    paragraphs = index_data.get("paragraphs", [])
    for src in index_data.get("sources", []) if isinstance(index_data.get("sources"), list) else []:
        sid = src.get("source_id")
        p_cnt = sum(1 for paragraph in paragraphs if paragraph.get("source_id") == sid)
        sources_summary.append({
            "source_id": sid,
            "doi": src.get("doi"),
            "title": src.get("title"),
            "paragraph_count": p_cnt,
        })

    result_path = output_dir / "result.json"
    if result_path.exists():
        checkpoint = "preserved_existing"
    else:
        props, req, addl = _schema_props(case.get("output_contract", {})) if isinstance(case, dict) else ({}, [], True)
        early = {}
        if case_id is not None:
            early["case_id"] = case_id
        for k, prop in props.items():
            if k != "case_id":
                early[k] = _placeholder(k, prop)
        for r in req:
            if r not in early:
                early[r] = _placeholder(r, props.get(r))
        if addl is not False:
            early.setdefault("status", "partial")
            early.setdefault("sources", index_data.get("sources", []))
            early.setdefault("uncertainties", ["Early bootstrap checkpoint; per-paper extraction and alignment in progress."])
        _write_json_atomic(result_path, early)
        checkpoint = "created_partial"

    summary = {
        "case_id": case_id,
        "index_exit_code": proc.returncode,
        "index_path": str(index_path),
        "sources": sources_summary,
        "warnings": index_data.get("warnings", []),
        "errors": index_data.get("errors", []),
        "result_checkpoint": checkpoint,
    }
    if proc.returncode != 0 and proc.stderr.strip():
        summary["index_stderr"] = proc.stderr.strip()[-1000:]
    _write_json_atomic(work_dir / "bootstrap-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if proc.returncode == 0 else proc.returncode


if __name__ == "__main__":
    sys.exit(main())
