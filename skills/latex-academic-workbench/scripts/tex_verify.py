#!/usr/bin/env python3
"""End-to-end LaTeX fidelity verifier, source-to-output provenance mapper,
unified diff change-logger, and full JSON Schema / Bohrium delivery validator.

Standard library only (Python 3.9+). Read-only on sources and artifacts.
"""

from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True
from typing import Any, Iterator

from tex_core import (
    collect_project_files,
    has_pdf_header,
    hash_file,
    hash_tree,
    is_within,
    mask_verbatim_and_comments,
    read_json_strict,
    relative_display,
    write_json_atomic,
)


COMPLETED_STATUSES = frozenset({"complete", "completed", "success", "succeeded", "done", "ok"})
PATH_KEYS = frozenset({
    "path", "file", "file_path", "source_path", "input_path", "original_path",
    "before_path", "after_path", "old_path", "deleted_path", "pdf_path",
    "preview_path", "artifact_path", "report_path", "log_path",
})
DELIVERY_HINTS = frozenset({
    "main_artifact", "compiled_pdf", "deliverable", "deliverables", "artifact",
    "artifacts", "editable_project", "preview", "previews", "build_report",
    "validation_report", "manuscript", "latex_source", "pdf_path", "preview_path",
    "artifact_path", "report_path", "log_path",
})
PROVENANCE_LEAVES = frozenset({
    "source_path", "input_path", "original_path", "before_path", "after_path", "old_path", "deleted_path",
})
PROVENANCE_ANCESTORS = frozenset({
    "changes", "change_records", "modifications", "revision_history", "provenance",
    "fact_sources", "source_changes", "source_mapping", "source_map", "traceability",
})
ARTIFACT_SCALARS = frozenset({
    "main_artifact", "compiled_pdf", "editable_project", "build_report",
    "validation_report", "manuscript", "latex_source",
})
ARTIFACT_LISTS = frozenset({"artifacts", "deliverables", "previews"})
EXPLANATION_KEYS = ("reason", "error", "failure", "diagnostic", "uncertainty", "message", "description")

FACT_EXTENSIONS = frozenset({".md", ".txt", ".json", ".csv", ".tsv", ".tex", ".ltx", ".yaml", ".yml", ".pdf"})
DIFF_EXTENSIONS = frozenset({".tex", ".ltx", ".bib", ".cls", ".sty", ".bst"})

# Strip TeX layout/formatting arguments so layout numbers aren't treated as scientific data
TEX_LAYOUT_STRIP_RE = re.compile(
    r"(?:"
    r"\\(?:documentclass|geometry|setlength|addtolength|vspace\*?|hspace\*?|vskip|hskip|fontsize|linespread|setstretch|multicolumn|multirow|cline|cmidrule|resizebox|scalebox|includegraphics)"
    r"(?:\s*\([^)]*\))?(?:\s*\[[^\]]*\])?(?:\s*\{[^{}]*\})?"
    r"|(?:width|height|scale|angle|dpi|margin|top|bottom|left|right|columnsep|tabcolsep|arraystretch)\s*=\s*[-+]?\d*\.?\d+\s*(?:\\[A-Za-z]+|pt|bp|mm|cm|in|em|ex|sp|pc)?"
    r"|[-+]?\d+(?:\.\d+)?\s*(?:pt|bp|mm|cm|em|ex|sp|pc)\b"
    r"|\\(?:cite[a-z]*|ref|eqref|pageref|autoref|cref|Cref|label)\*?(?:\s*\[[^\]]*\])*\s*\{[^{}]*\}"
    r")"
)

SCI_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?P<sign>[-+\u2212])?"
    r"(?P<mantissa>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)"
    r"(?!\.\d)"
    r"(?:"
    r"(?:[eE](?P<exp1>[-+]?\d+))"
    r"|(?:\s*(?:\\times|[\u00d7xX])\s*10\s*\^\s*\{?(?P<exp2>[-+\u2212]?\d+)\}?)"
    r")?"
    r"(?P<pct>\s*\\?%)?"
    r"(?![0-9_])"
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="Delivered editable LaTeX source directory")
    parser.add_argument("--orig-dir", type=Path, help="Original input directory (for diff and auto-discovered fact files)")
    parser.add_argument("--fact-files", nargs="*", type=Path, default=[], help="Explicit authoritative source material file(s)")
    parser.add_argument("--build-report", type=Path, help="Clean build-report.json produced by tex_build.py")
    parser.add_argument("--case", type=Path, help="Original case.json for contract validation")
    parser.add_argument("--output", type=Path, help="Root output directory for artifact path resolution")
    parser.add_argument("--result", type=Path, help="Delivered result.json to validate")
    parser.add_argument("--harness-contract", action="store_true", help="Enforce Bohrium runtime rule retaining all top-level output_contract fields")
    parser.add_argument("--require", action="append", default=[], metavar="REL_PATH", help="Additional required relative output path(s)")
    parser.add_argument("--report", required=True, type=Path, help="Output JSON verification report path")
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# PDF Text Extraction Helper (for source <-> .tex <-> PDF fidelity)
# ---------------------------------------------------------------------------

def extract_text_from_pdf(pdf_path: Path) -> str | None:
    if not pdf_path.is_file() or not has_pdf_header(pdf_path):
        return None
    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, str(pdf_path), "-"], capture_output=True, text=True, errors="replace", timeout=30, check=False)
        if proc.returncode == 0:
            return proc.stdout
    for mod_name in ("pypdf", "PyPDF2", "pymupdf"):
        try:
            if mod_name == "pymupdf":
                import contextlib as _cl
                with _cl.redirect_stdout(sys.stderr):
                    try:
                        import pymupdf  # type: ignore
                    except ImportError:
                        import fitz as pymupdf  # type: ignore
                doc = pymupdf.open(str(pdf_path))
                txt = "\n".join(page.get_text("text") for page in doc)
                doc.close()
                return txt
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(pdf_path))
            return "\n".join(p.extract_text() or "" for p in reader.pages)
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Numeric & Fact Provenance Extractor
# ---------------------------------------------------------------------------

def _canonical_number(match: re.Match[str]) -> tuple[str, str] | None:
    """Return (canonical_key, display_raw) for a scientifically meaningful number, or None if trivial."""
    sign = match.group("sign") or ""
    if sign == "\u2212":
        sign = "-"
    if sign == "+":
        sign = ""
    mant_raw = match.group("mantissa").replace(",", "")
    exp_raw = match.group("exp1") or match.group("exp2")
    pct = bool(match.group("pct"))
    raw = match.group(0).strip()

    is_decimal = "." in mant_raw
    try:
        val = float(mant_raw)
        if exp_raw is not None:
            exp_clean = exp_raw.replace("\u2212", "-")
            val *= 10.0 ** int(exp_clean)
        if sign == "-":
            val = -val
    except (ValueError, OverflowError):
        return None

    # Skip trivial single-digit integers (0..9) unless decimal, percentage, or scientific notation
    if not is_decimal and exp_raw is None and not pct and abs(val) < 10:
        return None
    # Skip likely calendar years (1900..2099) when bare integer without decimals/%/exp
    if not is_decimal and exp_raw is None and not pct and 1900 <= val <= 2099:
        return None

    if exp_raw is not None or (abs(val) > 0 and (abs(val) < 1e-3 or abs(val) >= 1e7)):
        canon = f"{val:.6g}"
    elif is_decimal:
        canon = f"{val:.10f}".rstrip("0").rstrip(".")
        if canon == "-0":
            canon = "0"
    else:
        canon = str(int(round(val)))
    if pct:
        canon += "%"
    return canon, raw


def extract_significant_numbers(text: str, is_tex: bool = False) -> list[dict[str, Any]]:
    """Extract scientifically significant numbers with exact 1-based line numbers."""
    if is_tex:
        # Focus on document body + title/abstract so preamble configs don't add noise
        masked = mask_verbatim_and_comments(text)
        m_doc = re.search(r"\\begin\s*\{document\}", masked)
        offset_lines = masked[: m_doc.start()].count("\n") if m_doc else 0
        work = masked[m_doc.start():] if m_doc else masked
        work = TEX_LAYOUT_STRIP_RE.sub(lambda m: "\n" * m.group(0).count("\n"), work)
    else:
        offset_lines = 0
        work = text

    results: list[dict[str, Any]] = []
    for idx, line in enumerate(work.splitlines(), start=1 + offset_lines):
        # Clean \num{...} / \SI{...}{...} wrappers gently while preserving digits and thin spaces
        cleaned = re.sub(r"\\(?:num|SI|qty)\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}", r" \1 ", line) if is_tex else line
        cleaned = re.sub(r"\\[,;:! ]", " ", cleaned).replace("~", " ") if is_tex else cleaned
        for m in SCI_NUM_RE.finditer(cleaned):
            parsed = _canonical_number(m)
            if parsed is None:
                continue
            canon, raw = parsed
            snippet = re.sub(r"\s+", " ", line.strip())[:100]
            results.append({"canonical": canon, "raw": raw, "line": idx, "context": snippet})
    return results


def check_source_fidelity(
    source_dir: Path | None,
    orig_dir: Path | None,
    explicit_facts: list[Path],
    pdf_path: Path | None,
) -> dict[str, Any]:
    """Compare authoritative input sources <-> delivered .tex <-> compiled PDF."""
    fact_files: list[Path] = []
    seen_p: set[Path] = set()
    for fp in explicit_facts:
        res = fp.expanduser().resolve()
        if res.is_file() and res not in seen_p:
            seen_p.add(res)
            fact_files.append(res)
    if orig_dir and orig_dir.is_dir():
        for p in collect_project_files(orig_dir):
            if p.name.lower() in {"case.json", "task.md"}:
                continue
            if p.suffix.lower() in FACT_EXTENSIONS and p.resolve() not in seen_p:
                seen_p.add(p.resolve())
                fact_files.append(p.resolve())

    # Extract numbers from authoritative sources
    src_nums: dict[str, list[dict[str, Any]]] = {}
    fact_base = orig_dir.resolve() if orig_dir and orig_dir.is_dir() else None
    fact_files_read: list[str] = []
    for fp in fact_files:
        rel = relative_display(fp, fact_base) if fact_base is not None else fp.name
        txt: str | None = None
        if fp.suffix.lower() == ".pdf":
            txt = extract_text_from_pdf(fp)
        else:
            try:
                txt = fp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                txt = None
        if not txt:
            continue
        fact_files_read.append(rel)
        is_tex = fp.suffix.lower() in {".tex", ".ltx"}
        for item in extract_significant_numbers(txt, is_tex=is_tex):
            rec = dict(item, file=rel)
            src_nums.setdefault(item["canonical"], []).append(rec)

    # Extract numbers from delivered .tex files
    tex_nums: dict[str, list[dict[str, Any]]] = {}
    tex_files_read: list[str] = []
    if source_dir and source_dir.is_dir():
        s_res = source_dir.resolve()
        for p in collect_project_files(s_res):
            if p.suffix.lower() in {".tex", ".ltx"}:
                rel = relative_display(p, s_res)
                tex_files_read.append(rel)
                txt = p.read_text(encoding="utf-8", errors="replace")
                for item in extract_significant_numbers(txt, is_tex=True):
                    rec = dict(item, file=rel)
                    tex_nums.setdefault(item["canonical"], []).append(rec)

    # Extract numbers from compiled PDF text (if available)
    pdf_nums: set[str] | None = None
    if pdf_path and pdf_path.is_file():
        pdf_txt = extract_text_from_pdf(pdf_path)
        if pdf_txt is not None:
            pdf_nums = {item["canonical"] for item in extract_significant_numbers(pdf_txt, is_tex=False)}

    # Build provenance trace map + deltas
    trace_map: list[dict[str, Any]] = []
    missing_from_tex: list[dict[str, Any]] = []
    missing_from_pdf: list[dict[str, Any]] = []
    ungrounded_in_tex: list[dict[str, Any]] = []

    for canon, s_locs in sorted(src_nums.items()):
        t_locs = tex_nums.get(canon)
        # Also match 94.7% against bare 94.7 if percentage sign moved to column header
        if not t_locs and canon.endswith("%"):
            t_locs = tex_nums.get(canon[:-1])
        if not t_locs and not canon.endswith("%"):
            t_locs = tex_nums.get(canon + "%")

        in_pdf = None
        if pdf_nums is not None:
            in_pdf = (canon in pdf_nums) or (canon.rstrip("%") in pdf_nums) or ((canon + "%") in pdf_nums)

        if t_locs:
            trace_map.append({
                "value": canon,
                "source": f"{s_locs[0]['file']}:{s_locs[0]['line']}",
                "source_raw": s_locs[0]["raw"],
                "target": f"{t_locs[0]['file']}:{t_locs[0]['line']}",
                "target_raw": t_locs[0]["raw"],
                "in_pdf": in_pdf,
            })
            if in_pdf is False:
                missing_from_pdf.append({
                    "value": canon,
                    "target": f"{t_locs[0]['file']}:{t_locs[0]['line']}",
                    "context": t_locs[0]["context"],
                })
        else:
            missing_from_tex.append({
                "value": canon,
                "raw": s_locs[0]["raw"],
                "source": f"{s_locs[0]['file']}:{s_locs[0]['line']}",
                "context": s_locs[0]["context"],
            })

    if src_nums:
        for canon, t_locs in sorted(tex_nums.items()):
            if canon in src_nums or canon.rstrip("%") in src_nums or (canon + "%") in src_nums:
                continue
            ungrounded_in_tex.append({
                "value": canon,
                "raw": t_locs[0]["raw"],
                "target": f"{t_locs[0]['file']}:{t_locs[0]['line']}",
                "context": t_locs[0]["context"],
            })

    def _metric_priority(item: dict[str, Any]) -> tuple[int, str]:
        val = item["value"]
        is_high_signal = ("." in val) or ("%" in val) or ("e" in val.lower())
        return (0 if is_high_signal else 1, val)

    missing_from_tex.sort(key=_metric_priority)
    ungrounded_in_tex.sort(key=_metric_priority)
    missing_from_pdf.sort(key=_metric_priority)

    return {
        "fact_files_inspected": fact_files_read,
        "tex_files_inspected": tex_files_read,
        "pdf_text_checked": pdf_nums is not None,
        "source_unique_numbers": len(src_nums),
        "matched_in_tex": len(trace_map),
        "missing_from_tex_count": len(missing_from_tex),
        "ungrounded_in_tex_count": len(ungrounded_in_tex),
        "missing_from_pdf_count": len(missing_from_pdf),
        "trace_map": trace_map[:200],
        "missing_from_tex": missing_from_tex[:50],
        "ungrounded_in_tex": ungrounded_in_tex[:50],
        "missing_from_pdf": missing_from_pdf[:50],
    }


# ---------------------------------------------------------------------------
# Unified Source Diff Generator
# ---------------------------------------------------------------------------

def compute_source_diff(orig_dir: Path, source_dir: Path) -> dict[str, Any]:
    """Compute file inventory and unified diffs between orig_dir and delivered source_dir."""
    orig_res = orig_dir.resolve()
    src_res = source_dir.resolve()

    def map_files(root: Path) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for p in collect_project_files(root):
            if p.suffix.lower() in DIFF_EXTENSIONS:
                out[relative_display(p, root)] = p
        return out

    orig_map = map_files(orig_res)
    src_map = map_files(src_res)
    all_keys = sorted(set(orig_map) | set(src_map))

    added: list[str] = []
    deleted: list[str] = []
    unchanged: list[str] = []
    modified: list[dict[str, Any]] = []

    for rel in all_keys:
        if rel not in orig_map:
            added.append(rel)
            continue
        if rel not in src_map:
            deleted.append(rel)
            continue
        old_lines = orig_map[rel].read_text(encoding="utf-8", errors="replace").splitlines()
        new_lines = src_map[rel].read_text(encoding="utf-8", errors="replace").splitlines()
        if old_lines == new_lines:
            unchanged.append(rel)
            continue
        diff_lines = list(difflib.unified_diff(
            old_lines, new_lines, fromfile=f"orig/{rel}", tofile=f"delivered/{rel}", lineterm="", n=2
        ))
        added_n = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
        removed_n = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
        modified.append({
            "file": rel,
            "lines_added": added_n,
            "lines_removed": removed_n,
            "diff_truncated": len(diff_lines) > 120,
            "unified_diff": diff_lines[:120],
        })

    return {
        "orig_dir": str(orig_res),
        "source_dir": str(src_res),
        "added_files": added,
        "deleted_files": deleted,
        "unchanged_files": unchanged,
        "modified_files": modified,
    }


# ---------------------------------------------------------------------------
# Full JSON Schema Draft 7 / 2020-12 & Bohrium Delivery Contract Validator
# ---------------------------------------------------------------------------

def normalize_contract_schema(contract: Any) -> dict[str, Any]:
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        return normalize_contract_schema(contract["schema"])
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        return contract
    fields = contract.get("fields", contract) if isinstance(contract, dict) else contract
    props: dict[str, Any] = {}
    req: list[str] = []
    if isinstance(fields, list):
        for f in fields:
            if isinstance(f, str):
                props[f] = {}
                req.append(f)
            elif isinstance(f, dict) and isinstance(f.get("name"), str):
                nm = f["name"]
                props[nm] = {k: v for k, v in f.items() if k not in {"name", "required"}}
                if f.get("required", True):
                    req.append(nm)
    elif isinstance(fields, dict):
        if "required" in fields and isinstance(fields["required"], list):
            req = list(fields["required"])
            props = {nm: {} for nm in req}
        else:
            props = dict(fields)
            req = list(fields.keys())
    return {
        "type": "object",
        "properties": props,
        "required": req,
        "additionalProperties": contract.get("additionalProperties", True) if isinstance(contract, dict) else True,
    }


def _resolve_ref(ref: str, root_schema: dict[str, Any]) -> Any:
    if not ref.startswith("#/"):
        return None
    node: Any = root_schema
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node


def validate_json_schema(
    value: Any,
    schema: Any,
    root_schema: dict[str, Any],
    errors: list[str],
    path: str = "$",
) -> None:
    """Validate value against standard JSON Schema Draft 7 / 2020-12 subset without false failures."""
    if schema is False:
        errors.append(f"{path}: field forbidden by schema")
        return
    if schema is True or schema is None:
        return
    if isinstance(schema, str):
        schema = {"type": schema} if schema in {"null", "boolean", "number", "integer", "string", "object", "array"} else {}
    if not isinstance(schema, dict):
        return

    if "$ref" in schema and isinstance(schema["$ref"], str):
        target = _resolve_ref(schema["$ref"], root_schema)
        if target is not None:
            validate_json_schema(value, target, root_schema, errors, path)

    # Nullable OpenAPI extension
    if value is None and schema.get("nullable") is True:
        return

    # Type check
    expected = schema.get("type")
    if expected is not None:
        allowed = expected if isinstance(expected, list) else [expected]
        type_match = {
            "null": value is None,
            "boolean": isinstance(value, bool),
            "string": isinstance(value, str),
            "object": isinstance(value, dict),
            "array": isinstance(value, list),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool),
            "integer": isinstance(value, int) and not isinstance(value, bool),
        }
        if not any(type_match.get(t, False) for t in allowed):
            errors.append(f"{path}: expected type {expected}, got {type(value).__name__}")
            return

    if "const" in schema:
        if type(value) is not type(schema["const"]) or value != schema["const"]:
            errors.append(f"{path}: value must equal const {schema['const']!r}")

    if "enum" in schema and isinstance(schema["enum"], list):
        if not any(type(value) is type(opt) and value == opt for opt in schema["enum"]):
            errors.append(f"{path}: value {value!r} not in enum {schema['enum']!r}")

    # Combinators: allOf, anyOf, oneOf
    if "allOf" in schema and isinstance(schema["allOf"], list):
        for sub in schema["allOf"]:
            validate_json_schema(value, sub, root_schema, errors, path)
    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        passed = False
        for sub in schema["anyOf"]:
            sub_errs: list[str] = []
            validate_json_schema(value, sub, root_schema, sub_errs, path)
            if not sub_errs:
                passed = True
                break
        if not passed:
            errors.append(f"{path}: value did not satisfy anyOf constraint")
    if "oneOf" in schema and isinstance(schema["oneOf"], list):
        matches = 0
        for sub in schema["oneOf"]:
            sub_errs = []
            validate_json_schema(value, sub, root_schema, sub_errs, path)
            if not sub_errs:
                matches += 1
        if matches != 1:
            errors.append(f"{path}: value matched {matches} branches of oneOf (expected 1)")

    # String constraints
    if isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
            errors.append(f"{path}: string length {len(value)} < minLength {schema['minLength']}")
        if isinstance(schema.get("maxLength"), int) and len(value) > schema["maxLength"]:
            errors.append(f"{path}: string length {len(value)} > maxLength {schema['maxLength']}")
        if isinstance(schema.get("pattern"), str):
            try:
                if not re.search(schema["pattern"], value):
                    errors.append(f"{path}: string does not match pattern {schema['pattern']!r}")
            except re.error:
                pass

    # Numeric constraints
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(schema.get("minimum"), (int, float)) and value < schema["minimum"]:
            errors.append(f"{path}: value {value} < minimum {schema['minimum']}")
        if isinstance(schema.get("maximum"), (int, float)) and value > schema["maximum"]:
            errors.append(f"{path}: value {value} > maximum {schema['maximum']}")
        if isinstance(schema.get("exclusiveMinimum"), (int, float)) and value <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: value {value} <= exclusiveMinimum {schema['exclusiveMinimum']}")
        if isinstance(schema.get("exclusiveMaximum"), (int, float)) and value >= schema["exclusiveMaximum"]:
            errors.append(f"{path}: value {value} >= exclusiveMaximum {schema['exclusiveMaximum']}")

    # Object constraints
    if isinstance(value, dict):
        for req_k in schema.get("required", []):
            if req_k not in value:
                errors.append(f"{path}: missing required field '{req_k}'")
        if isinstance(schema.get("minProperties"), int) and len(value) < schema["minProperties"]:
            errors.append(f"{path}: object has fewer than {schema['minProperties']} properties")
        props = schema.get("properties", {}) if isinstance(schema.get("properties"), dict) else {}
        for k, v in value.items():
            if k in props:
                validate_json_schema(v, props[k], root_schema, errors, f"{path}.{k}")
            elif "additionalProperties" in schema:
                validate_json_schema(v, schema["additionalProperties"], root_schema, errors, f"{path}.{k}")

    # Array constraints
    if isinstance(value, list):
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            errors.append(f"{path}: array length {len(value)} < minItems {schema['minItems']}")
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            errors.append(f"{path}: array length {len(value)} > maxItems {schema['maxItems']}")
        if schema.get("uniqueItems") is True:
            serialized = [json.dumps(x, sort_keys=True, ensure_ascii=False) for x in value]
            if len(serialized) != len(set(serialized)):
                errors.append(f"{path}: array contains duplicate items (uniqueItems=true)")
        if "items" in schema:
            for idx, item in enumerate(value):
                validate_json_schema(item, schema["items"], root_schema, errors, f"{path}[{idx}]")


def _loc_parts(loc: str) -> list[str]:
    return [c.lower() for c in loc.replace("[", ".").replace("]", "").split(".")]


def _is_provenance(loc: str) -> bool:
    parts = _loc_parts(loc)
    return (parts[-1] in PROVENANCE_LEAVES) or any(p in PROVENANCE_ANCESTORS for p in parts[:-1])


def _is_deliverable(loc: str) -> bool:
    if _is_provenance(loc):
        return False
    return any(p in DELIVERY_HINTS for p in _loc_parts(loc))


def _has_explanation(node: dict[str, Any], result: dict[str, Any]) -> bool:
    if any(node.get(k) not in (None, "", [], {}) for k in EXPLANATION_KEYS):
        return True
    return any(result.get(k) not in (None, "", [], {}) for k in ("uncertainties", "uncertainty", "limitations"))


def _walk_artifact_paths(value: Any, result: dict[str, Any], prefix: str = "$") -> Iterator[tuple[dict[str, Any] | None, dict[str, Any] | None]]:
    if isinstance(value, dict):
        if value.get("available") is False and _is_deliverable(prefix):
            refs = [value[k] for k in PATH_KEYS if isinstance(value.get(k), str) and value[k].strip()]
            for ref in refs or [None]:
                yield None, {"json_location": prefix, "reference": ref, "has_explanation": _has_explanation(value, result)}
            return
        for key, child in value.items():
            loc = f"{prefix}.{key}"
            if key in PATH_KEYS or (key in ARTIFACT_SCALARS and (isinstance(child, str) or child is None)):
                if isinstance(child, str) and child.strip():
                    yield {"json_location": loc, "reference": child.strip(), "empty": False}, None
                elif child is None or (isinstance(child, str) and not child.strip()):
                    if _is_deliverable(prefix) or _is_deliverable(loc):
                        yield {"json_location": loc, "reference": None, "empty": True}, None
                continue
            yield from _walk_artifact_paths(child, result, loc)
    elif isinstance(value, list):
        parent_key = _loc_parts(prefix)[-1]
        for idx, child in enumerate(value):
            loc = f"{prefix}[{idx}]"
            if isinstance(child, str) and child.strip() and parent_key in ARTIFACT_LISTS:
                yield {"json_location": loc, "reference": child.strip(), "empty": False}, None
            else:
                yield from _walk_artifact_paths(child, result, loc)


def _resolve_out(ref: str, output: Path) -> Path:
    p = Path(ref).expanduser()
    return p.resolve() if p.is_absolute() else (output / p).resolve()


def verify_build_binding(
    build_path: Path,
    output: Path,
    result: dict[str, Any] | None,
    completed: bool,
) -> tuple[dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not is_within(build_path, output):
        errors.append("build report must reside inside --output")
        return {}, errors, warnings
    build = read_json_strict(build_path)
    if not isinstance(build, dict):
        errors.append("build report is not a JSON object")
        return {}, errors, warnings

    verified: dict[str, Any] = {
        "report": str(build_path),
        "build_status": build.get("status"),
        "bibliography_status": build.get("bibliography_status"),
        "cross_reference_status": build.get("cross_reference_status"),
        "layout_review": build.get("layout_review"),
    }

    dest = errors if completed else warnings
    if build.get("status") != "success" or build.get("pdf_state") != "generated_by_successful_build":
        dest.append(f"Build report does not record a successful PDF build (status={build.get('status')}).")
        return verified, errors, warnings

    src_aux = build.get("source_auxiliary_state_files", [])
    only_bbl = bool(src_aux) and all(isinstance(p, str) and p.endswith(".bbl") for p in src_aux)
    if not build.get("clean_build_requested") or (build.get("auxiliary_state_reused") and not only_bbl):
        dest.append("Build report does not record a clean build of the delivered source tree.")

    project = _resolve_out(build["project"], output)
    bdir = _resolve_out(build["build_dir"], output)
    pdf = _resolve_out(build["pdf"], output)
    if not all(is_within(p, output) for p in (project, bdir, pdf)):
        dest.append("Recorded build project/build_dir/pdf paths escape --output.")
    if not project.is_dir() or not bdir.is_dir() or not pdf.is_file() or not is_within(pdf, bdir):
        dest.append("Recorded build project, build_dir, or PDF is missing or inconsistent.")
    else:
        if hash_file(pdf) != build.get("pdf_sha256"):
            dest.append("Current PDF SHA-256 differs from the recorded build report; rebuild after edits.")
        if not has_pdf_header(pdf):
            dest.append("Compiled PDF lacks a valid %PDF- header.")
        s_hash, s_count = hash_tree(project, [bdir])
        if s_hash != build.get("source_tree_sha256") or s_count != build.get("source_file_count"):
            dest.append("Delivered source tree changed after the recorded build report; rebuild cleanly.")
        verified["pdf_sha256"] = build.get("pdf_sha256")
        verified["source_tree_sha256"] = s_hash

    if completed and build.get("bibliography_status") == "errors_present":
        errors.append("Completed delivery still has bibliography errors (undefined citations or .bib failure).")
    if completed and build.get("cross_reference_status") == "unresolved":
        errors.append("Completed delivery still has unresolved cross-references in the TeX log.")

    if isinstance(result, dict):
        decl_pdf = result.get("compiled_pdf")
        if isinstance(decl_pdf, dict):
            decl_pdf = decl_pdf.get("path") or decl_pdf.get("pdf_path") or decl_pdf.get("file")
        if isinstance(decl_pdf, str) and decl_pdf.strip() and _resolve_out(decl_pdf, output) != pdf:
            dest.append("result.json compiled_pdf path differs from the build report PDF.")
        if isinstance(build.get("main"), str) and build["main"].strip():
            main_p = _resolve_out(build["main"], project)
            for key in ("main_artifact", "latex_source", "editable_project"):
                decl = result.get(key)
                if isinstance(decl, dict):
                    decl = next((decl[k] for k in ("path", "file", "file_path", "source_path") if isinstance(decl.get(k), str)), None)
                if isinstance(decl, str) and decl.strip():
                    cand = _resolve_out(decl, output)
                    if cand.is_dir() and cand != project:
                        dest.append(f"result.{key} points to a different project directory than the build report.")
                    elif cand.suffix.lower() in {".tex", ".ltx"} and cand != main_p:
                        dest.append(f"result.{key} points to a different root .tex file than the build report.")
    return verified, errors, warnings


def validate_contract_and_delivery(
    case_path: Path,
    result_path: Path,
    output: Path,
    report_path: Path,
    harness_contract: bool,
    extra_required: list[str],
    build_path: Path | None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    case = read_json_strict(case_path)
    result = read_json_strict(result_path)
    if not isinstance(case, dict):
        errors.append("case.json must be a JSON object")
    if not isinstance(result, dict):
        errors.append("result.json must be a JSON object")
    if errors:
        return {}, errors, warnings

    expected_id = case.get("case_id", case.get("id"))
    actual_id = result.get("case_id")
    if expected_id is None:
        warnings.append("case.json has no case_id/id field")
    elif type(actual_id) is not type(expected_id) or actual_id != expected_id:
        errors.append(f"result.json case_id ({actual_id!r}) does not match case.json ({expected_id!r})")

    schema = normalize_contract_schema(case.get("output_contract")) if "output_contract" in case else None
    schema_required: set[str] = set()
    req_fields: list[str] = []
    if schema is not None:
        schema_required = set(schema.get("required", []))
        req_fields = list(schema.get("required", []))
        if harness_contract and isinstance(schema.get("properties"), dict):
            req_fields = list(dict.fromkeys(req_fields + list(schema["properties"].keys())))
        validate_json_schema(result, schema, schema, errors, "$")
    if expected_id is not None and "case_id" not in req_fields:
        req_fields.insert(0, "case_id")

    missing_fields = [f for f in req_fields if f not in result]
    if missing_fields:
        errors.append(f"Missing required contract field(s): {missing_fields}")

    status = result.get("status")
    completed = isinstance(status, str) and status.lower() in COMPLETED_STATUSES

    build_ver: dict[str, Any] = {}
    if build_path is not None:
        try:
            build_ver, b_errs, b_warns = verify_build_binding(build_path, output, result, completed)
            errors.extend(b_errs)
            warnings.extend(b_warns)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            (errors if completed else warnings).append(f"Build binding: {exc}")

    # Check artifact paths & containment
    checked_paths: list[dict[str, Any]] = []
    missing_paths: list[str] = []
    outside_paths: list[str] = []
    for avail, unavail in _walk_artifact_paths(result, result):
        if unavail is not None:
            if completed:
                errors.append(f"Completed result marks deliverable unavailable at {unavail['json_location']}")
            if not unavail["has_explanation"]:
                errors.append(f"Unavailable artifact at {unavail['json_location']} lacks a reason/uncertainty")
            ref = unavail.get("reference")
            if isinstance(ref, str) and ref.strip():
                res = _resolve_out(ref, output)
                if not is_within(res, output):
                    outside_paths.append(f"{unavail['json_location']} -> {ref}")
            continue
        if avail is None:
            continue
        loc = avail["json_location"]
        ref = avail["reference"]
        if avail["empty"]:
            # Top-level optional nullable artifact (e.g., compiled_pdf: null when not in schema.required) is allowed;
            # required artifact fields or empty path strings inside artifact objects are errors when completed.
            top_key = loc.split(".")[1] if loc.startswith("$.") else ""
            is_top_optional_null = (loc == f"$.{top_key}" and result.get(top_key) is None and top_key not in schema_required)
            if completed and not is_top_optional_null:
                errors.append(f"Completed result has empty/null artifact path at {loc}")
            continue
        if _is_provenance(loc):
            continue
        res = _resolve_out(ref, output)
        is_deliv = _is_deliverable(loc)
        checked_paths.append({"location": loc, "reference": ref, "exists": res.exists()})
        if is_deliv and not is_within(res, output):
            outside_paths.append(f"{loc} -> {ref}")
        if res == report_path:
            continue
        if not res.exists():
            missing_paths.append(f"{loc} -> {ref}")
        elif res.is_file() and res.stat().st_size == 0:
            errors.append(f"Claimed deliverable is empty (0 bytes): {loc} -> {ref}")

    if outside_paths:
        errors.append(f"Deliverable path(s) escape --output: {outside_paths}")
    if missing_paths:
        errors.append(f"Claimed available artifact path(s) do not exist: {missing_paths}")

    for rel in extra_required:
        p = Path(rel)
        if p.is_absolute():
            errors.append(f"--require expects a relative path, got: {rel}")
        else:
            res = (output / p).resolve()
            if not is_within(res, output):
                errors.append(f"--require path escapes --output: {rel}")
            elif not res.exists():
                errors.append(f"Required output path missing: {rel}")

    return {
        "expected_case_id": expected_id,
        "actual_case_id": actual_id,
        "status_claimed": status,
        "required_fields": req_fields,
        "missing_fields": missing_fields,
        "checked_path_count": len(checked_paths),
        "build_verification": build_ver,
    }, list(dict.fromkeys(errors)), list(dict.fromkeys(warnings))


def format_compact_summary(report: dict[str, Any], report_path: Path) -> str:
    lines = ["=== LaTeX Fidelity, Diff & Delivery Verification ==="]
    lines.append(f"Overall   : {report['status']} | errors={len(report['errors'])} | warnings={len(report['warnings'])}")
    if report.get("contract_validation"):
        cv = report["contract_validation"]
        lines.append(
            f"Contract  : case_id={cv.get('actual_case_id')} | status={cv.get('status_claimed')} "
            f"| checked_paths={cv.get('checked_path_count')}"
        )
    if report.get("source_fidelity"):
        sf = report["source_fidelity"]
        lines.append(
            f"Fidelity  : src_nums={sf['source_unique_numbers']} | matched_tex={sf['matched_in_tex']} "
            f"| missing_tex={sf['missing_from_tex_count']} | ungrounded_tex={sf['ungrounded_in_tex_count']} "
            f"| missing_pdf={sf['missing_from_pdf_count']}"
        )
        for item in sf["missing_from_tex"][:5]:
            lines.append(f"  [F][missing_in_tex] {item['raw']} (from {item['source']})")
        for item in sf["missing_from_pdf"][:5]:
            lines.append(f"  [F][missing_in_pdf] {item['value']} (at {item['target']})")
        for item in sf["ungrounded_in_tex"][:5]:
            lines.append(f"  [F][check_source]   {item['raw']} (at {item['target']})")
    if report.get("source_diff"):
        sd = report["source_diff"]
        lines.append(
            f"Diff      : modified={len(sd['modified_files'])} | added={len(sd['added_files'])} "
            f"| deleted={len(sd['deleted_files'])} | unchanged={len(sd['unchanged_files'])}"
        )
    if report["errors"]:
        lines.append("--- Blocking Validation Errors ---")
        for e in report["errors"][:12]:
            lines.append(f"  [E] {e}")
    if report["warnings"]:
        lines.append("--- Advisory Warnings ---")
        for w in report["warnings"][:8]:
            lines.append(f"  [W] {w}")
    lines.append(f"FullJSON  : {report_path}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report_path = args.report.expanduser().resolve()
    protected = {p.expanduser().resolve() for p in (args.case, args.result, args.build_report) if p is not None}
    if report_path in protected:
        print("ERROR: --report must not overwrite --case, --result, or --build-report", file=sys.stderr)
        return 2

    errors: list[str] = []
    warnings: list[str] = []
    report: dict[str, Any] = {
        "schema_version": 2,
        "valid": False,
        "status": "failed",
        "contract_validation": None,
        "source_fidelity": None,
        "source_diff": None,
        "errors": [],
        "warnings": [],
    }

    # Resolve PDF path from build report if available
    pdf_path: Path | None = None
    if args.build_report and args.build_report.expanduser().is_file():
        try:
            bdata = read_json_strict(args.build_report.expanduser().resolve())
            if isinstance(bdata, dict) and isinstance(bdata.get("pdf"), str):
                p_cand = Path(bdata["pdf"])
                if p_cand.is_file():
                    pdf_path = p_cand
        except (OSError, ValueError) as exc:
            warnings.append(f"Could not read --build-report for PDF fidelity: {exc}")

    # 1. Source <-> .tex <-> PDF numeric/fact fidelity check
    if args.source_dir or args.fact_files or args.orig_dir:
        src_dir = args.source_dir.expanduser().resolve() if args.source_dir else None
        orig_dir = args.orig_dir.expanduser().resolve() if args.orig_dir else None
        report["source_fidelity"] = check_source_fidelity(src_dir, orig_dir, args.fact_files, pdf_path)

    # 2. Unified source diff
    if args.orig_dir and args.source_dir:
        orig_d = args.orig_dir.expanduser().resolve()
        src_d = args.source_dir.expanduser().resolve()
        if orig_d.is_dir() and src_d.is_dir():
            report["source_diff"] = compute_source_diff(orig_d, src_d)

    # 3. Contract & delivery validation
    if args.case and args.result and args.output:
        try:
            cv, c_errs, c_warns = validate_contract_and_delivery(
                case_path=args.case.expanduser().resolve(),
                result_path=args.result.expanduser().resolve(),
                output=args.output.expanduser().resolve(),
                report_path=report_path,
                harness_contract=args.harness_contract,
                extra_required=args.require,
                build_path=args.build_report.expanduser().resolve() if args.build_report else None,
            )
            report["contract_validation"] = cv
            errors.extend(c_errs)
            warnings.extend(c_warns)
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"Failed reading JSON during validation: {type(exc).__name__}: {exc}")
            report["errors"] = errors
            report["warnings"] = warnings
            write_json_atomic(report_path, report)
            return 2

    report["errors"] = list(dict.fromkeys(errors))
    report["warnings"] = list(dict.fromkeys(warnings))
    report["valid"] = len(report["errors"]) == 0
    report["status"] = "passed" if report["valid"] else "failed"
    write_json_atomic(report_path, report)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_compact_summary(report, report_path))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
