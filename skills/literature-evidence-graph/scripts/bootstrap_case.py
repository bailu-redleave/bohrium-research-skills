#!/usr/bin/env python3
"""One-command case bootstrap for literature-evidence-graph.

1. Runs material_index.py to discover and index all supplied papers (JSON/XML/MD/TXT/PDF).
2. Runs analyze_corpus.py to build /app/work/corpus-digest.md and /app/work/extraction-hints.json.
3. Summarizes output_contract requirements into /app/work/contract-summary.json.
4. Writes a non-overwriting early partial /app/output/result.json checkpoint preserving
   case_id and every declared output_contract field.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True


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


def _schema_props(contract):
    if isinstance(contract, dict):
        for wk in SCHEMA_WRAPPERS:
            if isinstance(contract.get(wk), dict):
                return _schema_props(contract[wk])
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        req = list(contract.get("required") or contract.get("required_fields") or [])
        props = dict(contract["properties"])
        for name in req:
            props.setdefault(name, {})
        return props, req, contract.get("additionalProperties", True)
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
        if isinstance(contract, dict) and fields is contract:
            req_list = list(contract.get("required") or contract.get("required_fields") or [])
            if req_list:
                for name in req_list:
                    spec = contract.get(name)
                    props[name] = spec if isinstance(spec, dict) else ({"type": spec} if isinstance(spec, str) else {})
                for name, spec in contract.items():
                    if name not in CONTRACT_METADATA and isinstance(spec, dict) and name not in props:
                        props[name] = spec
                req = req_list
            else:
                props = {k: v for k, v in contract.items() if k not in CONTRACT_METADATA}
                req = list(props.keys())
        else:
            props = dict(fields)
            req = list(fields.keys())
    return props, req, contract.get("additionalProperties", True) if isinstance(contract, dict) else True


def _placeholder(key, prop):
    if key in ("status", "run_status"):
        enum = prop.get("enum") if isinstance(prop, dict) else None
        if isinstance(enum, list) and enum:
            return next((v for v in ("partial", "in_progress", "pending") if v in enum), enum[0])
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
        return enum[0] if isinstance(enum, list) and enum else ""
    if "boolean" in types:
        return False
    if "integer" in types or "number" in types:
        return 0
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--material",
        action="append",
        type=Path,
        default=[],
        help="Explicit material file path for nonstandard filenames; repeat for multiple papers",
    )
    parser.add_argument("--skip-analyze", action="store_true", help="Skip corpus-digest.md / extraction-hints.json generation")
    args = parser.parse_args(argv)

    case = _read_json(args.case) if args.case.is_file() else {}
    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    work_dir = args.work.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    script_dir = Path(__file__).resolve().parent
    index_path = work_dir / "material-index.json"
    command = [sys.executable, "-B", str(script_dir / "material_index.py"), "--input", str(args.input), "--output", str(index_path)]
    for material in args.material:
        command.extend(["--material", str(material)])
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")

    index_data = _read_json(index_path) if index_path.is_file() else {}
    sources_summary = []
    paragraphs = index_data.get("paragraphs", [])
    for src in index_data.get("sources", []) if isinstance(index_data.get("sources"), list) else []:
        sid = src.get("source_id")
        p_cnt = len({p.get("paragraph_id") for p in paragraphs if p.get("source_id") == sid})
        sources_summary.append(
            {
                "source_id": sid,
                "format": src.get("format", "json"),
                "doi": src.get("doi"),
                "title": src.get("title"),
                "paragraph_count": p_cnt,
            }
        )

    # Run corpus analysis automatically when passages exist
    hints_path = work_dir / "extraction-hints.json"
    digest_path = work_dir / "corpus-digest.md"
    sources_dir = work_dir / "sources"
    analysis_summary = None
    if not args.skip_analyze and paragraphs:
        aproc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(script_dir / "analyze_corpus.py"),
                "--index",
                str(index_path),
                "--hints-output",
                str(hints_path),
                "--digest-output",
                str(digest_path),
                "--sources-dir",
                str(sources_dir),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if aproc.returncode == 0 and aproc.stdout.strip():
            try:
                analysis_summary = json.loads(aproc.stdout)
            except Exception:
                analysis_summary = {"status": "completed"}

    # Contract summary for clear agent reference
    props, req, addl = _schema_props(case.get("output_contract", {})) if isinstance(case, dict) else ({}, [], True)
    contract_summary = {
        "case_id": case_id,
        "has_custom_contract": bool(props),
        "required_fields": req,
        "declared_properties": {
            k: {
                "type": v.get("type") if isinstance(v, dict) else None,
                "enum": v.get("enum") if isinstance(v, dict) else None,
            }
            for k, v in props.items()
        },
        "additional_properties_allowed": addl is not False,
    }
    _write_json_atomic(work_dir / "contract-summary.json", contract_summary)

    result_path = output_dir / "result.json"
    if result_path.exists():
        checkpoint = "preserved_existing"
    else:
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
            early.setdefault(
                "uncertainties",
                ["Early bootstrap checkpoint; per-paper extraction and alignment in progress."],
            )
        _write_json_atomic(result_path, early)
        checkpoint = "created_partial"

    summary = {
        "case_id": case_id,
        "index_exit_code": proc.returncode,
        "index_path": str(index_path),
        "digest_path": str(digest_path) if digest_path.is_file() else None,
        "hints_path": str(hints_path) if hints_path.is_file() else None,
        "contract_summary_path": str(work_dir / "contract-summary.json"),
        "sources": sources_summary,
        "missing_materials": index_data.get("missing_materials", []),
        "parse_failures": index_data.get("parse_failures", []),
        "duplicate_conflicts_count": len(index_data.get("duplicate_conflicts", [])),
        "analysis": analysis_summary,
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
