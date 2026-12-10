#!/usr/bin/env python3
"""Initialize early result.json checkpoints and validate parsed PDF deliveries.

Standard library only (optional PyMuPDF page-count peek during init). Supports:
  - init: inventory PDFs in --input with SHA-256 and write a non-overwriting early partial result.json.
  - check: validate strict JSON, case_id, original output_contract fields (--harness-contract),
           artifact path containment/existence, multi-PDF source SHA-256, physical PDF page bounds,
           and cited block_id / line_id / table_id anchor existence.
"""

from __future__ import annotations

from contextlib import redirect_stdout
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
sys.dont_write_bytecode = True
import unicodedata

from pathlib import Path
from typing import Any

QUOTE_TRANSLATION = str.maketrans({
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
    "\ufb05": "st", "\ufb06": "st",
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-",
})

PATH_KEYS = {
    "path", "file", "file_path", "artifact_path", "document_path",
    "output_path", "report_path", "parsed_path", "markdown_path", "main_artifact", "preview",
}
PAGE_KEYS = {"pdf_page", "page", "page_number"}
PAGE_LIST_KEYS = {"pages", "pdf_pages", "page_numbers"}
BLOCK_ID_KEYS = {"block_id"}
BLOCK_ID_LIST_KEYS = {"block_ids", "source_block_ids"}
LINE_ID_KEYS = {"line_id", "source_line_id"}
LINE_ID_LIST_KEYS = {"line_ids", "source_line_ids"}
TABLE_ID_KEYS = {"table_id"}
TABLE_ID_LIST_KEYS = {"table_ids", "segment_table_ids"}
FORMULA_ID_KEYS = {"formula_id"}
FORMULA_ID_LIST_KEYS = {"formula_ids"}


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
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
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
    """Choose a safe non-success initial placeholder respecting declared types and enums."""
    if key == "status":
        enum = prop.get("enum") if isinstance(prop, dict) else None
        if isinstance(enum, list) and enum:
            for cand in ("partial", "in_progress", "pending", "incomplete", "unreadable", "failed", "blocked", "error"):
                if cand in enum:
                    return cand
            non_success = [v for v in enum if str(v).lower() not in ("success", "completed", "ok", "passed", "done")]
            if non_success:
                return non_success[0]
            return enum[0]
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
        if isinstance(enum, list) and enum:
            non_success = [v for v in enum if str(v).lower() not in ("success", "completed", "ok", "passed")]
            return non_success[0] if non_success else enum[0]
        return ""
    if "boolean" in types:
        return False
    if "integer" in types or "number" in types:
        return 0
    return None


def _peek_pdf_pages(pdf_path: Path) -> int | None:
    try:
        with redirect_stdout(sys.stderr):
            try:
                import pymupdf as fitz_mod  # type: ignore
            except ImportError:
                import fitz as fitz_mod  # type: ignore
            with fitz_mod.open(str(pdf_path)) as d:
                return int(d.page_count)
    except Exception:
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
                rec: dict[str, Any] = {
                    "path": str(p),
                    "relative_path": p.relative_to(input_dir).as_posix(),
                    "size_bytes": p.stat().st_size,
                    "sha256": sha256_file(p),
                }
                pc = _peek_pdf_pages(p)
                if pc is not None:
                    rec["page_count"] = pc
                pdfs.append(rec)

    schema = extract_schema(case.get("output_contract"))
    result: dict[str, Any] = {}
    if case_id is not None:
        result["case_id"] = case_id
    for key, prop in schema.get("properties", {}).items():
        if key != "case_id":
            result[key] = placeholder_for_prop(key, prop)
    for req in schema.get("required", []):
        if req not in result:
            result[req] = placeholder_for_prop(req, schema.get("properties", {}).get(req))
    if schema.get("additionalProperties") is not False:
        result.setdefault("status", "partial")
        result.setdefault("sources", [{"file_name": Path(x["path"]).name, "sha256": x["sha256"]} for x in pdfs])
        result.setdefault("uncertainty", [{"item": "initial_checkpoint", "reason": "PDF parsing not yet completed", "pages": [], "effect": "Pending full extraction"}])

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
        "additional_properties_allowed": schema.get("additionalProperties", True) is not False,
        "result_checkpoint": checkpoint,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _norm_quote(text: str) -> str:
    val = text.replace("\u00ad", "")
    val = unicodedata.normalize("NFC", val).translate(QUOTE_TRANSLATION)
    return " ".join(val.split()).lower()


def _is_cjk_char(ch: str) -> bool:
    return bool(ch) and ("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef")


def _join_block_lines_for_grounding(lines: list[Any]) -> str:
    raw_out = ""
    rich_out = ""
    for ln in lines:
        if not isinstance(ln, dict):
            continue
        t = _norm_quote(str(ln.get("text") or ""))
        rt = _norm_quote(str(ln.get("rich_text") or ""))
        if t:
            if not raw_out:
                raw_out = t
            elif raw_out.endswith("-") and not raw_out.endswith("--") and t[:1].isalpha():
                raw_out = raw_out[:-1] + t
            elif _is_cjk_char(raw_out[-1]) and _is_cjk_char(t[0]):
                raw_out += t
            else:
                raw_out += " " + t
        if rt and rt != t:
            rich_out = (rich_out + " " + rt).strip()
    return f"{raw_out}\n{rich_out}".strip()


def _load_document_index(doc_paths: list[Path]) -> dict[str, Any]:
    valid_pages: set[int] = set()
    valid_blocks: set[str] = set()
    valid_lines: set[str] = set()
    valid_tables: set[str] = set()
    valid_formulas: set[str] = set()
    doc_hashes: dict[str, str] = {}
    pages_by_doc: dict[str, set[int]] = {}
    page_text_blobs: dict[str, dict[int, str]] = {"__all__": {}}

    for dp in doc_paths:
        doc = read_strict_json(dp)
        if not isinstance(doc, dict) or not isinstance(doc.get("pages"), list) or not doc["pages"]:
            raise ValueError(f"--document {dp} must contain a nonempty parsed page list")
        pages = [p.get("page") for p in doc["pages"] if isinstance(p, dict)]
        if len(pages) != len(doc["pages"]) or any(type(p) is not int or p < 1 for p in pages) or len(set(pages)) != len(pages):
            raise ValueError(f"parsed page IDs in {dp} must be distinct positive integers")
        src = doc.get("source") or {}
        sha = src.get("sha256")
        fname = src.get("file_name") or dp.parent.name
        if isinstance(sha, str):
            doc_hashes[fname] = sha
            pages_by_doc[sha] = set(pages)
        pages_by_doc[fname] = set(pages)
        valid_pages.update(pages)
        for tid in doc.get("tables") or []:
            if isinstance(tid, str):
                valid_tables.add(tid)

        per_page_parts: dict[int, list[str]] = {}
        for p in doc["pages"]:
            pno = int(p["page"])
            parts = per_page_parts.setdefault(pno, [])
            for blk_list_key in ("blocks", "original_text_blocks_preserved"):
                for blk in p.get(blk_list_key) or []:
                    if isinstance(blk, dict) and isinstance(blk.get("id"), str):
                        valid_blocks.add(blk["id"])
                        lines = blk.get("lines") or []
                        if lines:
                            parts.append(_join_block_lines_for_grounding(lines))
                        elif blk.get("text"):
                            parts.append(_norm_quote(str(blk["text"])))
                        for ln in lines:
                            if isinstance(ln, dict) and isinstance(ln.get("id"), str):
                                valid_lines.add(ln["id"])
        # Also read sibling tables.json if present for logical table IDs & table cell text grounding
        sib_tables = dp.parent / "tables.json"
        if sib_tables.exists():
            try:
                tlist = read_strict_json(sib_tables)
                if isinstance(tlist, list):
                    for t in tlist:
                        if isinstance(t, dict):
                            if isinstance(t.get("id"), str):
                                valid_tables.add(t["id"])
                            tp = t.get("page")
                            if type(tp) is int:
                                t_parts = per_page_parts.setdefault(tp, [])
                                for row in t.get("rows") or []:
                                    if isinstance(row, list):
                                        t_parts.append(_norm_quote(" ".join(str(c) for c in row if c is not None)))
            except Exception:
                pass
        for lt in doc.get("logical_tables") or []:
            if isinstance(lt, dict) and isinstance(lt.get("logical_id"), str):
                valid_tables.add(lt["logical_id"])
        # Also read sibling formulas.json if present for formula_id verification & formula grounding
        sib_formulas = dp.parent / "formulas.json"
        if sib_formulas.exists():
            try:
                flist = read_strict_json(sib_formulas)
                if isinstance(flist, list):
                    for f in flist:
                        if isinstance(f, dict):
                            if isinstance(f.get("id"), str):
                                valid_formulas.add(f["id"])
                            fp = f.get("page")
                            if type(fp) is int:
                                f_parts = per_page_parts.setdefault(fp, [])
                                f_parts.append(_norm_quote(" ".join(str(f.get(k) or "") for k in ("text", "rich_text", "latex_candidate"))))
            except Exception:
                pass

        doc_blobs = {pno: "\n".join(x for x in pts if x) for pno, pts in per_page_parts.items()}
        page_text_blobs[fname] = doc_blobs
        if isinstance(sha, str):
            page_text_blobs[sha] = doc_blobs
        for pno, blob in doc_blobs.items():
            prev = page_text_blobs["__all__"].get(pno, "")
            page_text_blobs["__all__"][pno] = (prev + "\n" + blob).strip() if prev else blob

    return {
        "valid_pages": valid_pages,
        "valid_blocks": valid_blocks,
        "valid_lines": valid_lines,
        "valid_tables": valid_tables,
        "valid_formulas": valid_formulas,
        "doc_hashes": doc_hashes,
        "pages_by_doc": pages_by_doc,
        "page_text_blobs": page_text_blobs,
    }


def walk_check(
    value: Any,
    output_dir: Path,
    index: dict[str, Any] | None,
    errors: list[str],
    warnings: list[str],
    checked_paths: list[str],
    checked_pages: list[int],
    checked_anchors: list[str],
    checked_quotes: list[str] | None = None,
    unverified_quotes: list[dict[str, Any]] | None = None,
    prefix: str = "$",
) -> None:
    if checked_quotes is None:
        checked_quotes = []
    if unverified_quotes is None:
        unverified_quotes = []
    if isinstance(value, dict):
        # If this dict specifies a source pdf or sha256, scope page and quote checks to that specific document!
        scoped_pages = index["valid_pages"] if index else None
        scoped_blobs = index["page_text_blobs"]["__all__"] if index else None
        if index:
            for sk in ("sha256", "source_sha256", "pdf", "file_name", "source_file"):
                sv = value.get(sk)
                if isinstance(sv, str) and sv in index["pages_by_doc"]:
                    scoped_pages = index["pages_by_doc"][sv]
                    scoped_blobs = index["page_text_blobs"].get(sv, scoped_blobs)
                    break

        # Automatic quote-to-page grounding audit when dict pairs 'quote' with an integer page
        if index and scoped_blobs and isinstance(value.get("quote"), str):
            raw_q = value["quote"].strip()
            cited_page = next((value[pk] for pk in ("pdf_page", "page", "page_number") if type(value.get(pk)) is int), None)
            if cited_page is not None and len(raw_q) >= 6 and not (raw_q.startswith("<") and raw_q.endswith(">")):
                nq = _norm_quote(raw_q)
                if nq:
                    checked_quotes.append(raw_q)
                    page_blob = scoped_blobs.get(cited_page, "")
                    if nq not in page_blob:
                        other_pages = sorted(p for p, b in scoped_blobs.items() if p != cited_page and nq in b)
                        if other_pages:
                            msg = f"{prefix}.quote: quote not found on cited page {cited_page}; matched on page(s) {other_pages} — check page number!"
                        else:
                            msg = f"{prefix}.quote: quote not matched on page {cited_page} in extracted text — verify verbatim wording against rendered page."
                        warnings.append(msg)
                        unverified_quotes.append({"location": f"{prefix}.quote", "cited_page": cited_page, "matched_pages": other_pages})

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
                elif scoped_pages is not None and v not in scoped_pages:
                    errors.append(f"{loc}: PDF page {v} is outside parsed document pages {sorted(scoped_pages)[:10]}")
            elif k in PAGE_LIST_KEYS and isinstance(v, list):
                for idx_p, p_item in enumerate(v):
                    if type(p_item) is not int:
                        errors.append(f"{loc}[{idx_p}]: PDF physical page must be an integer")
                        continue
                    checked_pages.append(p_item)
                    if p_item < 1:
                        errors.append(f"{loc}[{idx_p}]: PDF physical page must be >= 1, got {p_item}")
                    elif scoped_pages is not None and p_item not in scoped_pages:
                        errors.append(f"{loc}[{idx_p}]: PDF page {p_item} is outside parsed document pages {sorted(scoped_pages)[:10]}")
            elif index and k in BLOCK_ID_KEYS and isinstance(v, str) and v.strip() and index["valid_blocks"]:
                checked_anchors.append(v.strip())
                if v.strip() not in index["valid_blocks"]:
                    warnings.append(f"{loc}: cited block_id '{v}' was not found in parsed document.json")
            elif index and k in BLOCK_ID_LIST_KEYS and isinstance(v, list) and index["valid_blocks"]:
                for idx_a, item in enumerate(v):
                    if isinstance(item, str) and item.strip():
                        checked_anchors.append(item.strip())
                        if item.strip() not in index["valid_blocks"]:
                            warnings.append(f"{loc}[{idx_a}]: cited block_id '{item}' was not found in parsed document.json")
            elif index and k in LINE_ID_KEYS and isinstance(v, str) and v.strip() and index["valid_lines"]:
                checked_anchors.append(v.strip())
                if v.strip() not in index["valid_lines"]:
                    warnings.append(f"{loc}: cited line_id '{v}' was not found in parsed document.json")
            elif index and k in LINE_ID_LIST_KEYS and isinstance(v, list) and index["valid_lines"]:
                for idx_a, item in enumerate(v):
                    if isinstance(item, str) and item.strip():
                        checked_anchors.append(item.strip())
                        if item.strip() not in index["valid_lines"]:
                            warnings.append(f"{loc}[{idx_a}]: cited line_id '{item}' was not found in parsed document.json")
            elif index and k in TABLE_ID_KEYS and isinstance(v, str) and v.strip() and index["valid_tables"]:
                checked_anchors.append(v.strip())
                if v.strip() not in index["valid_tables"]:
                    warnings.append(f"{loc}: cited table_id '{v}' was not found in parsed tables")
            elif index and k in TABLE_ID_LIST_KEYS and isinstance(v, list) and index["valid_tables"]:
                for idx_a, item in enumerate(v):
                    if isinstance(item, str) and item.strip():
                        checked_anchors.append(item.strip())
                        if item.strip() not in index["valid_tables"]:
                            warnings.append(f"{loc}[{idx_a}]: cited table_id '{item}' was not found in parsed tables")
            elif index and k in FORMULA_ID_KEYS and isinstance(v, str) and v.strip() and index["valid_formulas"]:
                checked_anchors.append(v.strip())
                if v.strip() not in index["valid_formulas"]:
                    warnings.append(f"{loc}: cited formula_id '{v}' was not found in parsed formulas.json")
            elif index and k in FORMULA_ID_LIST_KEYS and isinstance(v, list) and index["valid_formulas"]:
                for idx_a, item in enumerate(v):
                    if isinstance(item, str) and item.strip():
                        checked_anchors.append(item.strip())
                        if item.strip() not in index["valid_formulas"]:
                            warnings.append(f"{loc}[{idx_a}]: cited formula_id '{item}' was not found in parsed formulas.json")
            else:
                walk_check(v, output_dir, index, errors, warnings, checked_paths, checked_pages, checked_anchors, checked_quotes, unverified_quotes, loc)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            walk_check(item, output_dir, index, errors, warnings, checked_paths, checked_pages, checked_anchors, checked_quotes, unverified_quotes, f"{prefix}[{idx}]")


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

    # Validate declared top-level enum and JSON type constraints from output_contract
    type_checks = {
        "string": lambda x: isinstance(x, str),
        "integer": lambda x: type(x) is int,
        "number": lambda x: type(x) in (int, float),
        "boolean": lambda x: type(x) is bool,
        "array": lambda x: isinstance(x, list),
        "object": lambda x: isinstance(x, dict),
        "null": lambda x: x is None,
    }
    for prop_name, prop_def in schema.get("properties", {}).items():
        if prop_name not in result or not isinstance(prop_def, dict):
            continue
        val = result[prop_name]
        decl_type = prop_def.get("type")
        allowed_types = decl_type if isinstance(decl_type, list) else ([decl_type] if isinstance(decl_type, str) else [])
        if allowed_types:
            known_types = [t for t in allowed_types if t in type_checks]
            if known_types and not any(type_checks[t](val) for t in known_types):
                errors.append(f"Field '{prop_name}' has invalid type {type(val).__name__}; expected {known_types}")
        decl_enum = prop_def.get("enum")
        if isinstance(decl_enum, list) and decl_enum:
            if val is None and "null" in allowed_types:
                pass
            elif val not in decl_enum:
                errors.append(f"Field '{prop_name}' value {val!r} is not in allowed enum {decl_enum}")

    # Collect document.json path(s)
    doc_paths: list[Path] = list(args.document or [])
    if args.parsed_dir:
        pdir = args.parsed_dir.expanduser().resolve()
        if (pdir / "document.json").is_file():
            doc_paths.append(pdir / "document.json")
        else:
            doc_paths.extend(sorted(pdir.rglob("document.json")))
    doc_paths = list(dict.fromkeys(p.expanduser().resolve() for p in doc_paths))

    index: dict[str, Any] | None = None
    if doc_paths:
        index = _load_document_index(doc_paths)
        if args.source_pdf:
            actual_pdf_hashes = {p.name: sha256_file(p) for p in args.source_pdf}
            if len(args.source_pdf) == len(doc_paths) == 1:
                doc_single = read_strict_json(doc_paths[0])
                if doc_single.get("source", {}).get("sha256") != sha256_file(args.source_pdf[0]):
                    errors.append("source PDF SHA-256 differs from the parsed document index")
            else:
                indexed_shas = set(index["doc_hashes"].values())
                for pname, psha in actual_pdf_hashes.items():
                    if psha not in indexed_shas:
                        errors.append(f"source PDF '{pname}' SHA-256 differs from all provided parsed document indexes")
    elif args.source_pdf:
        raise ValueError("--source-pdf needs --document or --parsed-dir")

    checked_paths: list[str] = []
    checked_pages: list[int] = []
    checked_anchors: list[str] = []
    checked_quotes: list[str] = []
    unverified_quotes: list[dict[str, Any]] = []
    walk_check(
        result, output_dir, index, errors, warnings,
        checked_paths, checked_pages, checked_anchors, checked_quotes, unverified_quotes,
    )

    if not checked_pages and index is not None:
        warnings.append("No integer pdf_page/page fields found in result.json; verify evidence page anchors manually.")

    report = {
        "schema_version": "2.0",
        "valid": len(errors) == 0,
        "status": "passed" if not errors else "failed",
        "case_id": actual_id,
        "required_fields": required,
        "missing_fields": missing,
        "checked_document_count": len(doc_paths),
        "checked_artifact_count": len(checked_paths),
        "checked_page_count": len(checked_pages),
        "checked_anchor_count": len(checked_anchors),
        "checked_quote_count": len(checked_quotes),
        "unverified_quote_count": len(unverified_quotes),
        "errors": errors,
        "warnings": warnings,
    }
    if args.report:
        report_path = args.report.expanduser().resolve()
        inputs = {p.resolve() for p in [args.case, args.result, *doc_paths, *(args.source_pdf or [])] if p is not None}
        if report_path in inputs:
            raise ValueError("--report must not overwrite an input")
        write_json_atomic(report_path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


def _parse_answers_any(path: Path) -> dict[str, Any]:
    """Parse --answers file in JSON, zero-escape `=== <field>` blocks, or `key: value` plain text."""
    raw = path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        obj = read_strict_json(path)
        if not isinstance(obj, dict):
            raise ValueError("--answers JSON must be an object")
        return obj
    blk_re = re.compile(r"^(?:===|@@)\s+([A-Za-z_][A-Za-z0-9_.-]*)\s*$")
    kv_re = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*(.*)$")
    out: dict[str, Any] = {}
    cur_k: str | None = None
    cur_buf: list[str] = []

    def _flush() -> None:
        nonlocal cur_k, cur_buf
        if cur_k is not None:
            val_s = "\n".join(cur_buf).strip()
            if val_s.startswith("{") or val_s.startswith("["):
                try:
                    out[cur_k] = json.loads(val_s)
                except Exception:
                    out[cur_k] = val_s
            else:
                out[cur_k] = val_s
        cur_k = None
        cur_buf = []

    has_blocks = any(blk_re.match(ln) for ln in raw.splitlines())
    if has_blocks:
        for ln in raw.replace("\r\n", "\n").splitlines():
            bm = blk_re.match(ln)
            if bm:
                _flush()
                cur_k = bm.group(1).strip()
            elif cur_k is not None:
                cur_buf.append(ln)
        _flush()
    else:
        for ln in raw.replace("\r\n", "\n").splitlines():
            km = kv_re.match(ln.strip())
            if km:
                k, v = km.group(1).strip(), km.group(2).strip()
                if v.startswith("{") or v.startswith("["):
                    try:
                        out[k] = json.loads(v)
                    except Exception:
                        out[k] = v
                else:
                    out[k] = v
    return out


def _map_status_enum(desired: str, enum_vals: list[Any] | None) -> str:
    if not enum_vals:
        return desired
    allowed = [str(x) for x in enum_vals]
    if desired in allowed:
        return desired
    syns = {
        "success": ["success", "answered", "completed", "complete", "ok", "done"],
        "partial": ["partial", "partially_completed", "incomplete", "needs_review"],
        "unreadable": ["unreadable", "refused", "failed", "error", "blocked", "partial"],
    }
    for cand in syns.get(desired, [desired]):
        if cand in allowed:
            return cand
    return allowed[0]


def cmd_assemble(args: argparse.Namespace) -> int:
    """Assemble contract-compliant result.json from parsed PDF outputs + optional --answers (JSON or === blocks)."""
    case = read_strict_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case.json must contain a JSON object")
    case_id = case.get("case_id", case.get("id"))
    parsed_src = args.parsed_dir.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    # Copy parsed artifacts into output_dir/parsed unless already inside output_dir or --no-copy
    dest_parsed = parsed_src
    if not args.no_copy:
        try:
            parsed_src.relative_to(output_dir)
            already_inside = True
        except ValueError:
            already_inside = False
        if not already_inside and parsed_src.is_dir():
            dest_parsed = output_dir / "parsed"
            if dest_parsed.exists():
                shutil.rmtree(dest_parsed)
            shutil.copytree(parsed_src, dest_parsed)

    doc_paths = [dest_parsed / "document.json"] if (dest_parsed / "document.json").is_file() else sorted(dest_parsed.rglob("document.json"))
    sources_list: list[dict[str, Any]] = []
    sections_all: list[Any] = []
    tables_all: list[Any] = []
    formulas_all: list[Any] = []
    references_all: list[Any] = []
    uncertainties_all: list[dict[str, Any]] = []
    change_records_all: list[dict[str, Any]] = []
    artifacts_list: list[str] = []
    any_partial = False

    for dp in doc_paths:
        pdir = dp.parent
        doc_obj = read_strict_json(dp)
        src_meta = doc_obj.get("source") or {}
        qc_p = pdir / "qc_report.json"
        qc_obj = read_strict_json(qc_p) if qc_p.is_file() else {}
        sp_p = pdir / "structured_paper.json"
        sp_obj = read_strict_json(sp_p) if sp_p.is_file() else {}

        rel_dir = pdir.relative_to(output_dir).as_posix() if output_dir in pdir.parents or pdir == output_dir else pdir.name
        sources_list.append({
            "file_name": src_meta.get("file_name") or pdir.name,
            "sha256": src_meta.get("sha256") or qc_obj.get("source_sha256"),
            "backend": src_meta.get("backend"),
            "pdf_page_count": src_meta.get("pdf_page_count") or len(doc_obj.get("pages") or []),
            "parsed_dir": rel_dir,
        })
        if qc_obj.get("status") != "success":
            any_partial = True
        for w in (qc_obj.get("warnings") or []):
            uncertainties_all.append({
                "code": w.get("code", "warning"),
                "source": src_meta.get("file_name") or pdir.name,
                "pages": w.get("pages") or ([w["page"]] if w.get("page") is not None else []),
                "detail": w.get("message", ""),
            })
        if sp_obj:
            sections_all.extend(sp_obj.get("sections") or [])
            tables_all.extend(sp_obj.get("tables") or [])
            formulas_all.extend(sp_obj.get("formulas") or [])
            references_all.extend(sp_obj.get("references") or [])
        for fname in ("overview.md", "clean_paper.md", "structured_paper.json", "document.json", "document.md", "tables.md", "tables.json", "formulas.md", "qc_report.json"):
            fp = pdir / fname
            if fp.is_file():
                try:
                    artifacts_list.append(fp.relative_to(output_dir).as_posix())
                except ValueError:
                    artifacts_list.append(fp.name)
        change_records_all.append({
            "action": "deterministic_pdf_parse",
            "source": src_meta.get("file_name") or pdir.name,
            "backend": src_meta.get("backend"),
            "pages": len(doc_obj.get("pages") or []),
            "tables": len(sp_obj.get("tables") or []),
            "formulas": len(sp_obj.get("formulas") or []),
        })

    schema = extract_schema(case.get("output_contract"))
    props = schema.get("properties") or {}
    st_enum = props.get("status", {}).get("enum") if isinstance(props.get("status"), dict) else None
    desired_st = args.status or ("partial" if (any_partial or not doc_paths) else "success")
    mapped_st = _map_status_enum(desired_st, st_enum)

    answers = _parse_answers_any(args.answers.expanduser().resolve()) if args.answers else {}
    auto_map: dict[str, Any] = {
        "case_id": case_id,
        "status": mapped_st,
        "sources": sources_list,
        "sections": sections_all,
        "tables": tables_all,
        "formulas": formulas_all,
        "references": references_all,
        "uncertainty": uncertainties_all,
        "uncertainties": uncertainties_all,
        "change_records": change_records_all,
        "change_log": change_records_all,
        "artifacts": artifacts_list,
    }

    result_obj: dict[str, Any] = {}
    if case_id is not None:
        result_obj["case_id"] = case_id

    for key, prop in props.items():
        if key == "case_id":
            continue
        if key in answers:
            result_obj[key] = answers[key]
        elif key in auto_map:
            result_obj[key] = auto_map[key]
        else:
            result_obj[key] = placeholder_for_prop(key, prop)

    if schema.get("additionalProperties") is not False:
        for k, v in answers.items():
            if k != "case_id":
                result_obj[k] = v
        for k in ("status", "sources", "uncertainty", "change_records", "artifacts"):
            result_obj.setdefault(k, auto_map[k])

    if "status" in result_obj and isinstance(result_obj["status"], str):
        result_obj["status"] = _map_status_enum(result_obj["status"], st_enum)

    unfilled = [
        k for k in props
        if k != "case_id" and k not in answers and k not in auto_map and result_obj.get(k) in (None, "", [], {})
    ]

    result_path = output_dir / "result.json"
    write_json_atomic(result_path, result_obj)

    # Immediately run full harness-contract verification
    check_ns = argparse.Namespace(
        case=args.case,
        result=result_path,
        output_dir=output_dir,
        document=None,
        parsed_dir=dest_parsed,
        source_pdf=args.source_pdf,
        report=args.report,
        harness_contract=True,
    )
    rc = cmd_check(check_ns)
    if unfilled:
        print(f"NOTE: unfilled custom contract field(s): {unfilled} (populate via --answers)", file=sys.stderr)
    return rc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Inventory PDFs and write non-overwriting early partial result.json")
    p_init.add_argument("--case", required=True, type=Path)
    p_init.add_argument("--input", required=True, type=Path)
    p_init.add_argument("--output", required=True, type=Path)
    p_init.set_defaults(func=cmd_init)

    p_asm = sub.add_parser("assemble", help="Copy parsed artifacts, assemble contract-compliant result.json with optional --answers, and run check --harness-contract")
    p_asm.add_argument("--case", required=True, type=Path)
    p_asm.add_argument("--parsed-dir", required=True, type=Path)
    p_asm.add_argument("--output-dir", required=True, type=Path)
    p_asm.add_argument("--answers", type=Path, help="Optional JSON, === block, or key:value file for custom output_contract fields")
    p_asm.add_argument("--status", default=None, help="Optional explicit status (mapped safely to contract enum)")
    p_asm.add_argument("--source-pdf", action="append", type=Path, help="Original source PDF(s) for SHA-256 verification")
    p_asm.add_argument("--report", type=Path, help="Optional validation report output path")
    p_asm.add_argument("--no-copy", action="store_true", help="Do not copy parsed-dir into output-dir/parsed")
    p_asm.set_defaults(func=cmd_assemble)

    p_check = sub.add_parser("check", help="Validate result.json contract, artifacts, PDF page bounds, and cited anchors")
    p_check.add_argument("--case", required=True, type=Path)
    p_check.add_argument("--result", required=True, type=Path)
    p_check.add_argument("--output-dir", required=True, type=Path)
    p_check.add_argument("--document", action="append", type=Path, help="Parsed document.json path(s) (repeatable for multi-PDF)")
    p_check.add_argument("--parsed-dir", type=Path, help="Directory containing one or more parsed/*/document.json files")
    p_check.add_argument("--source-pdf", action="append", type=Path, help="Verify document.json belongs to this original PDF (repeatable)")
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
    raise SystemExit(main())
