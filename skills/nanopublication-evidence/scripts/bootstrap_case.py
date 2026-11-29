#!/usr/bin/env python3
"""Bootstrap a Nanopublication case: auto-index PDFs, inventory text sources, and checkpoint result.json."""

import argparse
import json
import os
from pathlib import Path
import sys

from pdf_index import PdfIndexError, extract_pages_with_backend, source_sha256, write_jsonl_atomic


def _read_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def _write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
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
    parser.add_argument("--backend", choices=("auto", "pdftotext", "pymupdf"), default="auto")
    args = parser.parse_args(argv)

    case = _read_json(args.case)
    case_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    input_dir = args.input.expanduser().resolve()
    work_dir = args.work.expanduser().resolve()
    output_dir = args.output.expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    sources = []
    indexed_pdfs = []
    index_errors = []
    src_num = 0
    if input_dir.is_dir():
        for pdf in sorted(input_dir.rglob("*")):
            if not pdf.is_file() or pdf.is_symlink() or pdf.suffix.lower() != ".pdf":
                continue
            src_num += 1
            sid = "src-{}".format(src_num)
            sha = source_sha256(pdf)
            out_jsonl = work_dir / "{}-{}.pages.jsonl".format(sid, pdf.stem)
            try:
                pages, warning, label = extract_pages_with_backend(pdf, layout=False, backend=args.backend)
                header = {
                    "record_type": "source",
                    "source_id": sid,
                    "file_name": pdf.name,
                    "sha256": sha,
                    "extraction": label,
                    "page_count": len(pages),
                    "text_character_count": sum(len(p) for p in pages),
                    "tool_warning": warning or None,
                }
                records = [header] + [
                    {"record_type": "page", "page": i, "text": txt, "text_character_count": len(txt)}
                    for i, txt in enumerate(pages, 1)
                ]
                write_jsonl_atomic(records, out_jsonl)
                sources.append({"source_id": sid, "file_name": pdf.name, "sha256": sha, "extraction": label})
                indexed_pdfs.append({"source_id": sid, "pdf": str(pdf), "index": str(out_jsonl), "pages": len(pages), "chars": header["text_character_count"], "extraction": label})
            except PdfIndexError as exc:
                index_errors.append({"source_id": sid, "pdf": str(pdf), "error": str(exc)})
                sources.append({"source_id": sid, "file_name": pdf.name, "sha256": sha, "extraction": "failed"})

        for txt in sorted(input_dir.rglob("*")):
            if not txt.is_file() or txt.is_symlink() or txt.suffix.lower() not in (".txt", ".md") or txt.name == "task.md":
                continue
            src_num += 1
            sid = "src-{}".format(src_num)
            sources.append({"source_id": sid, "file_name": txt.name, "sha256": source_sha256(txt), "extraction": "unverified-text"})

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
        if "sources" in early and isinstance(early["sources"], list) and not early["sources"]:
            early["sources"] = sources
        if addl is not False:
            early.setdefault("status", "partial")
            early.setdefault("sources", sources)
            early.setdefault("uncertainties", ["Early bootstrap checkpoint; claim extraction and evidence verification in progress."])
        _write_json_atomic(result_path, early)
        checkpoint = "created_partial"

    summary = {
        "case_id": case_id,
        "indexed_pdfs": indexed_pdfs,
        "index_errors": index_errors,
        "source_count": len(sources),
        "result_checkpoint": checkpoint,
    }
    _write_json_atomic(work_dir / "bootstrap-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
