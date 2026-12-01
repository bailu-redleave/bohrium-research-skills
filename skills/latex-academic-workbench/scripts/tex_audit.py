#!/usr/bin/env python3
"""One-shot pre-flight static auditor for LaTeX projects, templates, formulas,
tables, citations, cross-references, and local toolchain availability.

Standard library only (Python 3.9+). Read-only on manuscript sources.
Emits a compact actionable summary to stdout and full JSON to --report.
"""

from __future__ import annotations

import argparse
import difflib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
sys.dont_write_bytecode = True
from typing import Any

from tex_core import (
    CJK_RE,
    collect_project_files,
    dependency_closure,
    detect_bib_and_aux_tools,
    extract_documentclass,
    extract_packages,
    is_escaped,
    is_within,
    iter_command_calls,
    line_number_at,
    locate_root,
    mask_verbatim_and_comments,
    parse_bib_text,
    read_balanced,
    read_json_strict,
    read_tex_sources,
    relative_display,
    select_engine,
    skip_ws,
    write_json_atomic,
)


EXTERNAL_TOOLS = (
    "pdflatex", "xelatex", "lualatex", "tectonic", "latexmk",
    "bibtex", "bibtex8", "biber", "makeindex",
    "pdftotext", "pdfinfo", "pdffonts", "pdftoppm", "kpsewhich", "fc-list",
)

PYTHON_PDF_LIBS = ("pypdf", "PyPDF2", "pymupdf", "pdfplumber")

STANDARD_CLASSES = frozenset({"article", "report", "book", "letter", "minimal", "proc", "slides"})

# Packages that should be loaded BEFORE hyperref
LOAD_BEFORE_HYPERREF = frozenset({
    "amsmath", "amsthm", "geometry", "float", "algorithm", "listings",
    "longtable", "setspace", "titlesec", "footmisc", "tabularx", "subcaption",
})

# Packages that MUST be loaded AFTER hyperref
LOAD_AFTER_HYPERREF = frozenset({
    "cleveref", "glossaries", "glossaries-extra", "bookmark", "hypcap",
})

MUTUALLY_INCOMPATIBLE_PAIRS = (
    ("natbib", "biblatex", "natbib and biblatex conflict; keep only the bibliography system required by the template."),
    ("cite", "natbib", "cite conflicts with natbib; remove cite when using natbib."),
    ("cite", "biblatex", "cite conflicts with biblatex; remove cite when using biblatex."),
    ("subcaption", "subfig", "subcaption and subfig are incompatible; use only one subfigure package."),
    ("subcaption", "subfigure", "subcaption and legacy subfigure are incompatible; prefer subcaption or template default."),
    ("subfig", "subfigure", "subfig and legacy subfigure are incompatible; keep only one."),
)

CITE_COMMANDS = (
    "cite", "citep", "citet", "citealt", "citealp", "citeauthor", "citeyear",
    "citeyearpar", "citenum", "autocite", "parencite", "textcite", "footcite",
    "fullcite", "supercite", "smartcite", "nocite", "Cite", "Citep", "Citet",
    "Autocite", "Parencite", "Textcite",
)

REF_COMMANDS = (
    "ref", "eqref", "pageref", "autoref", "nameref", "cref", "Cref",
    "vref", "Vref", "fref", "Fref", "tref", "Tref", "subref",
)

UNNUMBERED_MATH_ENVS = frozenset({
    "equation*", "align*", "gather*", "multline*", "flalign*", "alignat*", "eqnarray*",
})

NUMBERED_MULTIROW_MATH_ENVS = frozenset({
    "align", "gather", "flalign", "alignat", "eqnarray",
})

MATH_ENVS = frozenset({
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "flalign", "flalign*", "alignat", "alignat*",
    "eqnarray", "eqnarray*", "math", "displaymath",
})

TABLE_ENVS = frozenset({
    "tabular", "tabular*", "tabularx", "tabulary", "longtable", "array", "supertabular",
})

FLOAT_ENVS = frozenset({"table", "table*", "figure", "figure*", "longtable"})

IMAGE_EXTS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".mps", ".tif", ".tiff")
UNSUPPORTED_NATIVE_IMG_EXTS = frozenset({".svg", ".webp", ".bmp", ".gif", ".heic"})


def issue(
    severity: str,
    category: str,
    message: str,
    file: str | None = None,
    line: int | None = None,
    hint: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    obj: dict[str, Any] = {
        "severity": severity,  # "error" | "warning" | "info"
        "category": category,
        "file": file,
        "line": line,
        "message": message,
    }
    if hint:
        obj["hint"] = hint
    if extra:
        obj.update(extra)
    return obj


def probe_toolchain() -> dict[str, Any]:
    tools = {name: shutil.which(name) for name in EXTERNAL_TOOLS}
    py_pdf = {name: bool(importlib.util.find_spec(name)) for name in PYTHON_PDF_LIBS}
    return {
        "python_version": sys.version.split()[0],
        "tools_available": {k: bool(v) for k, v in tools.items()},
        "tool_paths": {k: v for k, v in tools.items() if v},
        "python_pdf_libs": py_pdf,
    }


def classify_files(directory: Path) -> dict[str, list[str]]:
    cats: dict[str, list[str]] = {
        "tex_files": [],
        "bib_files": [],
        "template_files": [],
        "figures": [],
        "source_materials": [],
        "other": [],
    }
    for path in collect_project_files(directory):
        rel = relative_display(path, directory)
        suf = path.suffix.lower()
        if suf in {".tex", ".ltx"}:
            cats["tex_files"].append(rel)
        elif suf == ".bib":
            cats["bib_files"].append(rel)
        elif suf in {".cls", ".sty", ".bst", ".bbx", ".cbx", ".def", ".cfg"}:
            cats["template_files"].append(rel)
        elif suf in {".png", ".jpg", ".jpeg", ".eps", ".svg", ".tif", ".tiff", ".webp"}:
            cats["figures"].append(rel)
        elif suf in {".md", ".txt", ".json", ".csv", ".tsv", ".pdf", ".docx", ".xlsx", ".yaml", ".yml", ".xml"}:
            cats["source_materials"].append(rel)
        else:
            cats["other"].append(rel)
    return cats


def summarize_case(case_path: Path) -> dict[str, Any]:
    data = read_json_strict(case_path)
    if not isinstance(data, dict):
        return {"error": "case.json is not a JSON object"}
    case_id = data.get("case_id", data.get("id"))
    contract = data.get("output_contract")
    fields: list[str] = []
    required: list[str] = []
    if isinstance(contract, dict):
        schema = contract.get("schema", contract) if isinstance(contract.get("schema"), dict) else contract
        if isinstance(schema.get("properties"), dict):
            fields = list(schema["properties"].keys())
            required = list(schema.get("required", []))
        elif isinstance(contract.get("fields"), list):
            for item in contract["fields"]:
                if isinstance(item, str):
                    fields.append(item)
                    required.append(item)
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    fields.append(item["name"])
                    if item.get("required", True):
                        required.append(item["name"])
        elif isinstance(contract.get("fields"), dict):
            fields = list(contract["fields"].keys())
            required = list(fields)
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
                required.append(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                fields.append(item["name"])
                if item.get("required", True):
                    required.append(item["name"])
    return {
        "case_id": case_id,
        "has_output_contract": "output_contract" in data,
        "contract_fields": fields,
        "required_fields": required,
        "raw_case": data,
    }


def _default_checkpoint_val(prop: Any) -> Any:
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


def maybe_write_checkpoint(case_summary: dict[str, Any], output_dir: Path) -> str:
    result_path = output_dir / "result.json"
    if result_path.exists():
        return "preserved_existing"
    raw = case_summary.get("raw_case")
    if not isinstance(raw, dict):
        return "skipped_invalid_case"
    result: dict[str, Any] = {}
    case_id = case_summary.get("case_id")
    if case_id is not None:
        result["case_id"] = case_id
    contract = raw.get("output_contract")
    schema = contract.get("schema", contract) if isinstance(contract, dict) and isinstance(contract.get("schema"), dict) else contract
    props = schema.get("properties", {}) if isinstance(schema, dict) and isinstance(schema.get("properties"), dict) else {}
    for key in case_summary.get("contract_fields", []):
        if key == "case_id":
            continue
        prop = props.get(key, {})
        if key == "status":
            enum = prop.get("enum") if isinstance(prop, dict) else None
            if isinstance(enum, list) and enum:
                result[key] = next((v for v in ("partial", "in_progress", "pending") if v in enum), None)
            else:
                result[key] = "partial"
        else:
            result[key] = _default_checkpoint_val(prop)
    if "status" not in result and not (isinstance(schema, dict) and schema.get("additionalProperties") is False):
        result["status"] = "partial"
    write_json_atomic(result_path, result)
    return "created_partial"


# ---------------------------------------------------------------------------
# Direction 1: Template (.cls/.sty) & Package Conflict Auditor
# ---------------------------------------------------------------------------

def _split_options(opt_str: str) -> list[str]:
    if not opt_str.strip():
        return []
    parts: list[str] = []
    depth = 0
    buf: list[str] = []
    for ch in opt_str:
        if ch == "{":
            depth += 1
            buf.append(ch)
        elif ch == "}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def audit_template_and_packages(
    main_path: Path,
    project: Path,
    closure: dict[Path, str],
    engine: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    main_res = main_path.resolve()

    # Collect class-preloaded packages & template metadata hooks from local .cls/.sty
    class_preloads: dict[str, dict[str, Any]] = {}
    template_defined_macros: set[str] = set()
    local_cls_files: list[str] = []
    for path, raw in closure.items():
        suf = path.suffix.lower()
        rel = relative_display(path, project)
        masked = mask_verbatim_and_comments(raw)
        if suf in {".cls", ".sty"}:
            if suf == ".cls":
                local_cls_files.append(rel)
            for pkg in extract_packages(masked):
                if pkg["name"] not in class_preloads:
                    class_preloads[pkg["name"]] = {
                        "file": rel,
                        "line": pkg["line"],
                        "options": _split_options(pkg["options"]),
                    }
            for m in re.finditer(r"\\(?:(?:re)?newcommand\*?|def|gdef|edef|DeclareRobustCommand\*?)\s*\{?\\([A-Za-z@]+)\}?", masked):
                template_defined_macros.add(m.group(1))
            for m in re.finditer(r"\\newenvironment\*?\s*\{([A-Za-z0-9*]+)\}", masked):
                template_defined_macros.add("env:" + m.group(1))

    # Inspect document class and ordered package loads in TeX files (root first)
    ordered_tex_paths = [main_res] + [
        p for p in sorted(closure) if p != main_res and p.suffix.lower() in {".tex", ".ltx"}
    ]
    doc_classes: list[dict[str, Any]] = []
    loaded_order: list[dict[str, Any]] = []
    first_load: dict[str, dict[str, Any]] = {}
    user_defined_macros: set[str] = set(template_defined_macros)

    # Seed first_load with class preloads so option clashes against local .cls are detected!
    for pkg_name, info in class_preloads.items():
        first_load[pkg_name] = {
            "source": f"class/style ({info['file']}:{info['line']})",
            "file": info["file"],
            "line": info["line"],
            "options": set(info["options"]),
        }

    for path in ordered_tex_paths:
        raw = closure.get(path, "")
        masked = mask_verbatim_and_comments(raw)
        rel = relative_display(path, project)
        if path == main_res:
            for c in extract_documentclass(masked):
                c_rec = dict(c, file=rel)
                doc_classes.append(c_rec)
        for m in re.finditer(r"\\(?:(?:re)?newcommand\*?|def|DeclareMathOperator\*?)\s*\{?\\([A-Za-z@]+)\}?", masked):
            user_defined_macros.add(m.group(1))
        for m in re.finditer(r"\\newenvironment\*?\s*\{([A-Za-z0-9*]+)\}|\\newtheorem\*?\s*\{([A-Za-z0-9*]+)\}", masked):
            env_nm = m.group(1) or m.group(2)
            if env_nm:
                user_defined_macros.add("env:" + env_nm)
        for pkg in extract_packages(masked):
            rec = dict(pkg, file=rel, option_list=_split_options(pkg["options"]))
            loaded_order.append(rec)
            name = pkg["name"]
            new_opts = set(rec["option_list"])
            if name in first_load:
                prev = first_load[name]
                extra_opts = new_opts - prev["options"]
                if extra_opts:
                    issues.append(issue(
                        "error", "package_option_clash",
                        f"Option clash for package '{name}': loaded with {sorted(extra_opts)} at {rel}:{pkg['line']}, "
                        f"but previously loaded at {prev['source']} with {sorted(prev['options']) or 'no options'}.",
                        file=rel, line=pkg["line"],
                        hint=f"Pass options via \\PassOptionsToPackage{{{','.join(sorted(extra_opts))}}}{{{name}}} before \\documentclass or consolidate into one \\usepackage call.",
                    ))
                else:
                    issues.append(issue(
                        "info", "duplicate_package_load",
                        f"Package '{name}' loaded again at {rel}:{pkg['line']} (already loaded at {prev['source']}).",
                        file=rel, line=pkg["line"],
                    ))
            else:
                first_load[name] = {
                    "source": f"{rel}:{pkg['line']}",
                    "file": rel,
                    "line": pkg["line"],
                    "options": new_opts,
                }

    all_loaded_names = set(first_load.keys())
    root_class_name = doc_classes[0]["name"] if doc_classes else ""
    is_standard_or_inspected_cls = (
        root_class_name in STANDARD_CLASSES
        or any(Path(c).stem == root_class_name for c in local_cls_files)
    )

    # Check mutually incompatible pairs
    for p1, p2, reason in MUTUALLY_INCOMPATIBLE_PAIRS:
        if p1 in all_loaded_names and p2 in all_loaded_names:
            issues.append(issue(
                "error", "package_conflict",
                f"Incompatible packages loaded together: '{p1}' and '{p2}'. {reason}",
                file=first_load[p2]["file"], line=first_load[p2]["line"],
                hint=reason,
            ))

    # Check hyperref load order in TeX preamble
    pkg_positions = {rec["name"]: (idx, rec) for idx, rec in enumerate(loaded_order)}
    if "hyperref" in pkg_positions:
        h_idx, h_rec = pkg_positions["hyperref"]
        for pkg_name in LOAD_BEFORE_HYPERREF:
            if pkg_name in pkg_positions and pkg_positions[pkg_name][0] > h_idx:
                p_rec = pkg_positions[pkg_name][1]
                issues.append(issue(
                    "warning", "package_load_order",
                    f"Package '{pkg_name}' is loaded AFTER 'hyperref' ({p_rec['file']}:{p_rec['line']} > {h_rec['file']}:{h_rec['line']}).",
                    file=p_rec["file"], line=p_rec["line"],
                    hint=f"Load '{pkg_name}' before 'hyperref' to prevent anchor/counter/command conflicts.",
                ))
        for pkg_name in LOAD_AFTER_HYPERREF:
            if pkg_name in pkg_positions and pkg_positions[pkg_name][0] < h_idx:
                p_rec = pkg_positions[pkg_name][1]
                issues.append(issue(
                    "error", "package_load_order",
                    f"Package '{pkg_name}' is loaded BEFORE 'hyperref' ({p_rec['file']}:{p_rec['line']} < {h_rec['file']}:{h_rec['line']}).",
                    file=p_rec["file"], line=p_rec["line"],
                    hint=f"Move \\usepackage{{{pkg_name}}} AFTER \\usepackage{{hyperref}}.",
                ))

    # Engine vs package consistency
    if engine == "pdflatex":
        unicode_pkgs = sorted(all_loaded_names & {"fontspec", "xeCJK", "ctex", "unicode-math", "polyglossia"})
        if unicode_pkgs:
            issues.append(issue(
                "error", "engine_package_mismatch",
                f"Unicode-only package(s) {unicode_pkgs} require xelatex or lualatex, not pdflatex.",
                file=relative_display(main_res, project),
                hint="Compile with --engine xelatex (or lualatex) and record the required engine.",
            ))
    elif engine in {"xelatex", "lualatex"} and "inputenc" in all_loaded_names:
        rec = first_load["inputenc"]
        issues.append(issue(
            "warning", "engine_package_redundant",
            f"Package 'inputenc' is redundant/discouraged under {engine} ({rec['source']}).",
            file=rec["file"], line=rec["line"],
            hint="Remove inputenc under XeLaTeX/LuaLaTeX unless compatibility with pdfLaTeX is required.",
        ))

    # Check missing packages for actually used commands/environments
    all_tex_masked_by_file = [
        (relative_display(p, project), mask_verbatim_and_comments(closure[p]))
        for p in ordered_tex_paths
    ]
    required_pkg_checks = [
        (r"\\(?:toprule|midrule|bottomrule|cmidrule)\b", {"booktabs"}, "booktabs", "Three-line table rules require \\usepackage{booktabs}."),
        (r"\\begin\s*\{tabularx\}", {"tabularx"}, "tabularx", "tabularx environment requires \\usepackage{tabularx}."),
        (r"\\begin\s*\{longtable\}", {"longtable"}, "longtable", "longtable environment requires \\usepackage{longtable}."),
        (r"\\multirow\b", {"multirow"}, "multirow", "\\multirow requires \\usepackage{multirow}."),
        (r"\\includegraphics\b", {"graphicx", "graphics"}, "graphicx", "\\includegraphics requires \\usepackage{graphicx}."),
        (r"\\begin\s*\{(?:align\*?|gather\*?|multline\*?|flalign\*?|split|cases)\}|\\eqref\b", {"amsmath", "mathtools"}, "amsmath", "AMS math environments/\\eqref require \\usepackage{amsmath}."),
        (r"\\(?:mathbb|mathfrak)\b", {"amssymb", "amsfonts", "unicode-math", "txfonts", "newtxmath"}, "amssymb", "\\mathbb/\\mathfrak require \\usepackage{amssymb} or amsfonts."),
        (r"\\(?:SI|qty|num|unit)\s*[\[{]", {"siunitx"}, "siunitx", "siunitx quantity macros require \\usepackage{siunitx}."),
        (r"\\(?:cref|Cref)\s*\{", {"cleveref"}, "cleveref", "\\cref/\\Cref require \\usepackage{cleveref} (loaded after hyperref)."),
        (r"\\(?:textcolor|colorbox)\s*\{", {"xcolor", "color"}, "xcolor", "Color macros require \\usepackage{xcolor}."),
        (r"\\(?:rowcolor|cellcolor)\s*\{", {"colortbl", "xcolor"}, "colortbl/xcolor[table]", "\\rowcolor/\\cellcolor require \\usepackage[table]{xcolor} or colortbl."),
    ]
    missing_sev = "error" if is_standard_or_inspected_cls else "warning"
    for pat_str, providers, label, hint_msg in required_pkg_checks:
        if all_loaded_names & providers:
            continue
        pat = re.compile(pat_str)
        for rel, masked in all_tex_masked_by_file:
            m = pat.search(masked)
            if m:
                # Skip if user/template explicitly defined the macro
                token = m.group(0).lstrip("\\")
                if token in user_defined_macros:
                    continue
                # Special case: colortbl is satisfied if xcolor has 'table' option
                if label == "colortbl/xcolor[table]" and "xcolor" in first_load and "table" in first_load["xcolor"]["options"]:
                    continue
                issues.append(issue(
                    missing_sev, "missing_package",
                    f"Command/environment '{m.group(0).strip()}' used without loading {label}.",
                    file=rel, line=line_number_at(masked, m.start()),
                    hint=hint_msg + ("" if is_standard_or_inspected_cls else " (Verify whether the non-local document class preloads it.)"),
                ))
                break

    # Check template frontmatter metadata & placeholders
    joined_tex = "\n".join(m for _, m in all_tex_masked_by_file)
    metadata_presence = {
        "has_title": bool(re.search(r"\\title\b", joined_tex)),
        "has_author": bool(re.search(r"\\author\b", joined_tex)),
        "has_maketitle": bool(re.search(r"\\maketitle\b", joined_tex)),
        "has_abstract": bool(re.search(r"\\begin\s*\{abstract\}|\\abstract\s*\{", joined_tex)),
        "has_keywords": bool(re.search(r"\\keywords\b|\\begin\s*\{keywords\}|\\begin\s*\{IEEEkeywords\}", joined_tex)),
    }
    if metadata_presence["has_title"] and not metadata_presence["has_maketitle"] and root_class_name not in {"letter", "standalone", "beamer"}:
        issues.append(issue(
            "warning", "template_metadata",
            "\\title is defined, but \\maketitle was not found in the document.",
            file=relative_display(main_res, project),
            hint="Verify whether the template uses \\maketitle or an alternate title command (e.g., \\titlepage).",
        ))

    placeholder_re = re.compile(r"\b(?:TODO|TBD|FIXME|XXX|Lorem ipsum)\b|\[(?:Insert|TODO|TBD)[^\]]*\]", re.IGNORECASE)
    for rel, masked in all_tex_masked_by_file:
        for m in placeholder_re.finditer(masked):
            issues.append(issue(
                "warning", "placeholder_text",
                f"Unresolved placeholder text '{m.group(0)}' in source.",
                file=rel, line=line_number_at(masked, m.start()),
                hint="Replace placeholder with verified source content or explicitly mark as a source gap/human-confirmation item.",
            ))

    template_info = {
        "document_classes": doc_classes,
        "local_class_files": local_cls_files,
        "class_preloaded_packages": {k: v["options"] for k, v in sorted(class_preloads.items())},
        "packages_loaded": list(dict.fromkeys(r["name"] for r in loaded_order)),
        "metadata_presence": metadata_presence,
    }
    return template_info, issues


# ---------------------------------------------------------------------------
# Direction 2: Structure, Delimiters & Mathematics Auditor
# ---------------------------------------------------------------------------

def audit_structure_and_math(
    project: Path,
    closure: dict[Path, str],
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    env_re = re.compile(r"\\(begin|end)\s*\{([^{}]+)\}")

    for path in sorted(closure):
        if path.suffix.lower() not in {".tex", ".ltx"}:
            continue
        rel = relative_display(path, project)
        masked = mask_verbatim_and_comments(closure[path])

        # 1. Environment \begin / \end stack balance
        stack: list[tuple[str, int, int]] = []
        env_spans: list[tuple[str, int, int, int]] = []  # (name, start_body, end_body, start_line)
        for m in env_re.finditer(masked):
            if is_escaped(masked, m.start()):
                continue
            kind, name = m.group(1), m.group(2).strip()
            ln = line_number_at(masked, m.start())
            if kind == "begin":
                stack.append((name, ln, m.end()))
            else:
                if not stack:
                    issues.append(issue(
                        "error", "environment_mismatch",
                        f"Stray \\end{{{name}}} with no matching \\begin{{{name}}}.",
                        file=rel, line=ln,
                    ))
                elif stack[-1][0] == name:
                    _, start_ln, body_start = stack.pop()
                    env_spans.append((name, body_start, m.start(), start_ln))
                else:
                    # Check if matching begin is deeper on stack
                    match_idx = next((idx for idx in range(len(stack) - 1, -1, -1) if stack[idx][0] == name), None)
                    if match_idx is not None:
                        unclosed_nm, unclosed_ln, _ = stack[-1]
                        issues.append(issue(
                            "error", "environment_mismatch",
                            f"Environment \\begin{{{unclosed_nm}}} (line {unclosed_ln}) was not closed before \\end{{{name}}} (line {ln}).",
                            file=rel, line=ln,
                            hint=f"Close \\end{{{unclosed_nm}}} or fix the mismatched environment name.",
                        ))
                        while len(stack) > match_idx:
                            nm_pop, s_ln, b_st = stack.pop()
                            if nm_pop == name:
                                env_spans.append((name, b_st, m.start(), s_ln))
                    else:
                        issues.append(issue(
                            "error", "environment_mismatch",
                            f"Mismatched \\end{{{name}}} (line {ln}); currently inside \\begin{{{stack[-1][0]}}} (line {stack[-1][1]}).",
                            file=rel, line=ln,
                        ))
        for unclosed_nm, unclosed_ln, _ in stack:
            issues.append(issue(
                "error", "unclosed_environment",
                f"Unclosed environment \\begin{{{unclosed_nm}}} opened at line {unclosed_ln}.",
                file=rel, line=unclosed_ln,
            ))

        # 2. Brace { / } balance check
        brace_stack: list[int] = []
        extra_close_reported = False
        i = 0
        n = len(masked)
        while i < n:
            ch = masked[i]
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "{":
                brace_stack.append(line_number_at(masked, i))
            elif ch == "}":
                if not brace_stack:
                    if not extra_close_reported:
                        issues.append(issue(
                            "error", "unmatched_brace",
                            f"Extra closing brace '}}' with no matching '{{'.",
                            file=rel, line=line_number_at(masked, i),
                            hint="Fix this earliest unmatched brace first; later errors are likely cascades.",
                        ))
                        extra_close_reported = True
                else:
                    brace_stack.pop()
            i += 1
        if brace_stack:
            issues.append(issue(
                "error", "unmatched_brace",
                f"{len(brace_stack)} unclosed opening brace(s) '{{' remaining at EOF; earliest opened at line {brace_stack[0]}.",
                file=rel, line=brace_stack[0],
                hint="Inspect around the earliest unclosed '{' to prevent runaway argument cascades.",
            ))

        # 3. Inline $ / $$ balance per paragraph (skipping \text{}/\mbox{} contents)
        # Strip \begin{document} preamble so TikZ/macro defs don't trip math heuristics
        doc_start_m = re.search(r"\\begin\s*\{document\}", masked)
        body_offset = doc_start_m.end() if doc_start_m else 0
        body_text = masked[body_offset:]
        # Check legacy $$...$$
        for m_dd in re.finditer(r"(?<!\\)\$\$", body_text):
            if not is_escaped(body_text, m_dd.start()):
                issues.append(issue(
                    "info", "legacy_display_math",
                    "Legacy TeX display math '$$' detected; prefer \\[...\\] or equation/align for proper spacing.",
                    file=rel, line=line_number_at(masked, body_offset + m_dd.start()),
                ))
                break  # Report once per file to avoid noise

        # Check unmatched single $ inside each paragraph (ignoring $$)
        para_start = 0
        for para in re.split(r"(\n[ \t]*\n)", body_text):
            if not para.strip():
                para_start += len(para)
                continue
            # Count unescaped single $ (not part of $$)
            dollars: list[int] = []
            j = 0
            plen = len(para)
            while j < plen:
                if para[j] == "\\" and j + 1 < plen:
                    j += 2
                    continue
                if para[j] == "$":
                    if j + 1 < plen and para[j + 1] == "$":
                        j += 2
                        continue
                    dollars.append(j)
                j += 1
            if len(dollars) % 2 == 1:
                ln = line_number_at(masked, body_offset + para_start + dollars[0])
                issues.append(issue(
                    "error", "unmatched_math_delimiter",
                    f"Odd number ({len(dollars)}) of inline '$' math delimiters in paragraph starting near line {ln}.",
                    file=rel, line=ln,
                    hint="Locate the missing '$' or escape a literal dollar sign as '\\$'.",
                ))
            para_start += len(para)

        # 4. Inspect each math environment for \left/\right, \label on unnumbered, trailing \\
        for env_name, b_start, b_end, s_line in env_spans:
            if env_name not in MATH_ENVS:
                continue
            env_body = masked[b_start:b_end]
            lefts = len(re.findall(r"\\left(?![A-Za-z])", env_body))
            rights = len(re.findall(r"\\right(?![A-Za-z])", env_body))
            if lefts != rights:
                issues.append(issue(
                    "error", "math_delimiter_mismatch",
                    f"Unbalanced \\left ({lefts}) vs \\right ({rights}) inside {env_name} (line {s_line}).",
                    file=rel, line=s_line,
                    hint="Pair every \\left with a matching \\right (use \\right. or \\left. for one-sided delimiters or fixed \\big/\\Big across line breaks).",
                ))
            if env_name in UNNUMBERED_MATH_ENVS:
                for lbl in iter_command_calls(env_body, ("label",), max_opt=0, max_req=1):
                    if lbl["args"]:
                        issues.append(issue(
                            "warning", "label_in_unnumbered_math",
                            f"\\label{{{lbl['args'][0]}}} placed inside unnumbered '{env_name}' environment.",
                            file=rel, line=line_number_at(masked, b_start + lbl["start"]),
                            hint="Use a numbered environment (equation/align) or remove the unreachable \\label.",
                        ))
            if env_name in NUMBERED_MULTIROW_MATH_ENVS:
                stripped_tail = env_body.rstrip()
                if re.search(r"\\\\\s*(?:\[[^\]]*\])?\s*$", stripped_tail):
                    issues.append(issue(
                        "warning", "trailing_newline_in_math",
                        f"Trailing '\\\\' right before \\end{{{env_name}}} produces an extra empty equation number.",
                        file=rel, line=line_number_at(masked, b_end),
                        hint=f"Remove the trailing '\\\\' on the last line of {env_name}.",
                    ))
            # Check \label on a line with \nonumber or \notag
            for offset_ln, raw_ln in enumerate(env_body.splitlines()):
                if re.search(r"\\label\s*\{", raw_ln) and re.search(r"\\(?:nonumber|notag)\b", raw_ln):
                    issues.append(issue(
                        "warning", "label_with_nonumber",
                        "\\label appears on the same line as \\nonumber/\\notag.",
                        file=rel, line=s_line + offset_ln,
                        hint="Remove \\nonumber/\\notag if the equation should be referenced, or move \\label to a numbered row.",
                    ))

    return issues


# ---------------------------------------------------------------------------
# Direction 3: Table & Float Precision Auditor
# ---------------------------------------------------------------------------

def parse_table_col_spec(spec: str) -> tuple[int, bool]:
    """Parse LaTeX tabular column specification -> (declared_column_count, has_vertical_rules)."""
    has_vrule = False

    def count_spec(s: str) -> int:
        nonlocal has_vrule
        cols = 0
        i = 0
        n = len(s)
        while i < n:
            ch = s[i]
            if ch in " \t\r\n":
                i += 1
                continue
            if ch == "|":
                has_vrule = True
                i += 1
                continue
            if ch == "*":
                # *{N}{inner}
                p1 = skip_ws(s, i + 1)
                g1 = read_balanced(s, p1, "{", "}")
                if g1 is None:
                    i += 1
                    continue
                p2 = skip_ws(s, g1[1])
                g2 = read_balanced(s, p2, "{", "}")
                if g2 is None:
                    i = g1[1]
                    continue
                try:
                    rep = int(g1[0].strip())
                except ValueError:
                    rep = 0
                cols += rep * count_spec(g2[0])
                i = g2[1]
                continue
            if ch in "@!><":
                # Modifier with braced argument @{...}, >{...}, <{...}, !{...}
                p1 = skip_ws(s, i + 1)
                g1 = read_balanced(s, p1, "{", "}")
                i = g1[1] if g1 else i + 1
                continue
            if ch in "pmb":
                # p{width}, m{width}, b{width}
                p1 = skip_ws(s, i + 1)
                g1 = read_balanced(s, p1, "{", "}")
                cols += 1
                i = g1[1] if g1 else i + 1
                continue
            if ch in "wW":
                # array pkg w{align}{width}
                p1 = skip_ws(s, i + 1)
                g1 = read_balanced(s, p1, "{", "}")
                if g1:
                    p2 = skip_ws(s, g1[1])
                    g2 = read_balanced(s, p2, "{", "}")
                    cols += 1
                    i = g2[1] if g2 else g1[1]
                else:
                    cols += 1
                    i += 1
                continue
            if ch == "D":
                # dcolumn D{sep}{out}{places}
                pos = i + 1
                for _ in range(3):
                    pos = skip_ws(s, pos)
                    g = read_balanced(s, pos, "{", "}")
                    if g:
                        pos = g[1]
                cols += 1
                i = pos
                continue
            if ch == "d":
                pos = skip_ws(s, i + 1)
                g = read_balanced(s, pos, "{", "}")
                cols += 1
                i = g[1] if g else i + 1
                continue
            if ch == "S":
                # siunitx S or S[options]
                pos = skip_ws(s, i + 1)
                if pos < n and s[pos] == "[":
                    g = read_balanced(s, pos, "[", "]")
                    i = g[1] if g else i + 1
                else:
                    i += 1
                cols += 1
                continue
            if ch.isalpha():
                # Standard l, c, r, X, Y, L, C, R, or custom \newcolumntype single letter
                cols += 1
                i += 1
                continue
            i += 1
        return cols

    return count_spec(spec), has_vrule


def _mask_nested_envs(body: str) -> str:
    """Replace inner \\begin{...}...\\end{...} blocks with spaces (keeping newlines)
    so nested tabulars/matrices don't add spurious & or \\\\ to the outer table.
    """
    buf = list(body)
    pat = re.compile(r"\\(begin|end)\s*\{([^{}]+)\}")
    depth = 0
    start_pos = 0
    for m in pat.finditer(body):
        if is_escaped(body, m.start()):
            continue
        if m.group(1) == "begin":
            if depth == 0:
                start_pos = m.start()
            depth += 1
        else:
            if depth > 0:
                depth -= 1
                if depth == 0:
                    for k in range(start_pos, m.end()):
                        if buf[k] != "\n":
                            buf[k] = " "
    return "".join(buf)


def _split_table_rows(body: str) -> list[tuple[str, int]]:
    """Split table body into (row_text, char_offset) at top-level \\\\ or \\tabularnewline."""
    rows: list[tuple[str, int]] = []
    n = len(body)
    depth = 0
    row_start = 0
    i = 0
    while i < n:
        ch = body[i]
        if ch == "{":
            if not is_escaped(body, i):
                depth += 1
            i += 1
            continue
        if ch == "}":
            if not is_escaped(body, i):
                depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0 and ch == "\\" and not is_escaped(body, i):
            if i + 1 < n and body[i + 1] == "\\":
                rows.append((body[row_start:i], row_start))
                j = i + 2
                # Skip optional * and [spacing]
                if j < n and body[j] == "*":
                    j += 1
                j = skip_ws(body, j)
                if j < n and body[j] == "[":
                    g = read_balanced(body, j, "[", "]")
                    if g:
                        j = g[1]
                row_start = j
                i = j
                continue
            if body.startswith(r"\tabularnewline", i) and not (i + 15 < n and body[i + 15].isalpha()):
                rows.append((body[row_start:i], row_start))
                row_start = i + 15
                i = row_start
                continue
        i += 1
    if row_start < n and body[row_start:].strip():
        rows.append((body[row_start:], row_start))
    return rows


def _clean_row_directives(row: str) -> str:
    """Strip non-cell table directives (rules, captions, longtable headers) to test if row has cells."""
    s = row
    # Remove commands with braced/bracketed args that are pure table formatting
    for cmd in ("cline", "cmidrule", "caption", "label", "rowcolor", "rowfont", "specialrule"):
        while True:
            m = re.search(r"\\" + cmd + r"(?![A-Za-z])", s)
            if not m:
                break
            pos = m.end()
            # Optional (...) for cmidrule(lr){2-4}
            pos = skip_ws(s, pos)
            if pos < len(s) and s[pos] == "(":
                g = read_balanced(s, pos, "(", ")")
                pos = g[1] if g else pos
            # Optional [...]
            pos = skip_ws(s, pos)
            if pos < len(s) and s[pos] == "[":
                g = read_balanced(s, pos, "[", "]")
                pos = g[1] if g else pos
            # Up to 3 required {...} for specialrule
            for _ in range(3 if cmd == "specialrule" else 1):
                pos = skip_ws(s, pos)
                if pos < len(s) and s[pos] == "{":
                    g = read_balanced(s, pos, "{", "}")
                    if g:
                        pos = g[1]
                    else:
                        break
                else:
                    break
            s = s[: m.start()] + " " + s[pos:]
    s = re.sub(
        r"\\(?:hline|toprule|midrule|bottomrule|addlinespace|endfirsthead|endhead|endfoot|endlastfoot|newpage|pagebreak|nopagebreak|noalign)\b(?:\s*\[[^\]]*\])?",
        " ",
        s,
    )
    return s.strip()


def _split_row_cells(row: str) -> list[str]:
    """Split a table row by unescaped top-level '&'."""
    cells: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(row):
        if ch == "{" and not is_escaped(row, i):
            depth += 1
        elif ch == "}" and not is_escaped(row, i):
            depth = max(0, depth - 1)
        elif ch == "&" and depth == 0 and not is_escaped(row, i):
            cells.append(row[start:i])
            start = i + 1
    cells.append(row[start:])
    return cells


def audit_tables_and_floats(
    project: Path,
    closure: dict[Path, str],
    engine: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    table_count = 0
    figure_count = 0
    graphics_dirs: list[Path] = [project.resolve()]

    # Discover \graphicspath{{dir1/}{dir2/}}
    for path, raw in closure.items():
        if path.suffix.lower() not in {".tex", ".ltx", ".cls", ".sty"}:
            continue
        masked = mask_verbatim_and_comments(raw)
        for call in iter_command_calls(masked, ("graphicspath",), max_opt=0, max_req=1):
            if call["args"]:
                for gdir in re.findall(r"\{([^{}]+)\}", call["args"][0]):
                    cand = (project / gdir.strip()).resolve()
                    if cand.is_dir() and cand not in graphics_dirs:
                        graphics_dirs.append(cand)

    for path in sorted(closure):
        if path.suffix.lower() not in {".tex", ".ltx"}:
            continue
        rel = relative_display(path, project)
        masked = mask_verbatim_and_comments(closure[path])

        # 1. Float inspections: \label before \caption, longtable inside table
        env_re = re.compile(r"\\(begin|end)\s*\{([^{}]+)\}")
        stack: list[tuple[str, int, int]] = []
        spans: list[tuple[str, int, int, int]] = []
        for m in env_re.finditer(masked):
            if is_escaped(masked, m.start()):
                continue
            kind, name = m.group(1), m.group(2).strip()
            if kind == "begin":
                stack.append((name, line_number_at(masked, m.start()), m.end()))
            elif stack and stack[-1][0] == name:
                nm, s_ln, b_st = stack.pop()
                spans.append((nm, b_st, m.start(), s_ln))
                if nm in {"table", "table*"}:
                    float_body = masked[b_st : m.start()]
                    if re.search(r"\\begin\s*\{longtable\}", float_body):
                        issues.append(issue(
                            "error", "longtable_in_table_float",
                            f"longtable nested inside floating '{nm}' environment (line {s_ln}).",
                            file=rel, line=s_ln,
                            hint="Remove the outer \\begin{table}...\\end{table}; longtable is self-floating and breaks across pages directly.",
                        ))

        for nm, b_st, b_ed, s_ln in spans:
            if nm not in FLOAT_ENVS:
                continue
            fbody = masked[b_st:b_ed]
            if nm in {"figure", "figure*"}:
                figure_count += 1
            # Check \label before \caption (skipping subfigure captions by looking at outer float level)
            outer_fbody = _mask_nested_envs(fbody) if nm != "longtable" else fbody
            cap_m = re.search(r"\\caption(?:\s*\[[^\]]*\])?\s*\{", outer_fbody)
            lbl_m = re.search(r"\\label\s*\{([^{}]+)\}", outer_fbody)
            if cap_m and lbl_m and lbl_m.start() < cap_m.start():
                issues.append(issue(
                    "error", "label_before_caption",
                    f"\\label{{{lbl_m.group(1)}}} appears BEFORE \\caption inside {nm} (line {line_number_at(masked, b_st + lbl_m.start())}).",
                    file=rel, line=line_number_at(masked, b_st + lbl_m.start()),
                    hint="Move \\label right AFTER \\caption (or inside \\caption{...}) so \\ref resolves to the float number rather than the enclosing section number.",
                ))

        # 2. Detect \resizebox / \scalebox wrapping tabular
        for call in iter_command_calls(masked, ("resizebox", "scalebox"), max_opt=1, max_req=3):
            joined_args = " ".join(call["args"])
            if re.search(r"\\begin\s*\{tabular", joined_args):
                issues.append(issue(
                    "warning", "table_resizebox_masking",
                    f"\\{call['command']} wraps a tabular environment (line {call['line']}).",
                    file=rel, line=call["line"],
                    hint="Avoid hiding wide tables via global scaling; prefer tabularx X columns, p{...} wrapping, booktabs, or table*.",
                ))

        # 3. Exact tabular column count & \multicolumn verification
        for nm, b_st, b_ed, s_ln in spans:
            if nm not in TABLE_ENVS:
                continue
            table_count += 1
            # Parse arguments right after \begin{nm}
            pos = skip_ws(masked, b_st)
            # Optional width arg for tabular*, tabularx, tabulary
            if nm in {"tabular*", "tabularx", "tabulary"}:
                g_w = read_balanced(masked, pos, "{", "}")
                if not g_w:
                    continue
                pos = skip_ws(masked, g_w[1])
            # Optional vertical alignment [t]/[b]/[c]
            if pos < b_ed and masked[pos] == "[":
                g_pos = read_balanced(masked, pos, "[", "]")
                if g_pos:
                    pos = skip_ws(masked, g_pos[1])
            g_spec = read_balanced(masked, pos, "{", "}")
            if not g_spec:
                continue
            col_spec_str, body_real_start = g_spec
            declared_cols, has_vrule = parse_table_col_spec(col_spec_str)
            if declared_cols <= 0:
                continue

            tbody = masked[body_real_start:b_ed]
            uses_booktabs = bool(re.search(r"\\(?:toprule|midrule|bottomrule)\b", tbody))
            if uses_booktabs and has_vrule:
                issues.append(issue(
                    "warning", "booktabs_vertical_rules",
                    f"Vertical rules '|' used with booktabs rules in {nm} (line {s_ln}).",
                    file=rel, line=s_ln,
                    hint="Remove '|' from the column specification for standard academic three-line tables.",
                ))

            flat_body = _mask_nested_envs(tbody)
            rows = _split_table_rows(flat_body)
            prev_had_multirow = False
            for row_text, row_offset in rows:
                cleaned = _clean_row_directives(row_text)
                if not cleaned:
                    continue
                cells = _split_row_cells(cleaned)
                effective_cols = 0
                has_mc = False
                for cell in cells:
                    mc_m = re.search(r"\\multicolumn\s*\{(\d+)\}", cell)
                    if mc_m:
                        has_mc = True
                        effective_cols += int(mc_m.group(1))
                    else:
                        effective_cols += 1
                row_line = line_number_at(masked, body_real_start + row_offset)
                if effective_cols > declared_cols:
                    issues.append(issue(
                        "error", "table_extra_alignment_tab",
                        f"Table ({nm} at line {s_ln}) row at line {row_line} has {effective_cols} effective columns, exceeding declared {declared_cols} columns (spec '{col_spec_str}').",
                        file=rel, line=row_line,
                        hint="Fix extra '&' or \\multicolumn span count in this row, or update the column specification.",
                    ))
                elif effective_cols < declared_cols and not has_mc and not prev_had_multirow and len(cells) > 1:
                    issues.append(issue(
                        "warning", "table_short_row",
                        f"Table ({nm} at line {s_ln}) row at line {row_line} has {effective_cols} cells vs {declared_cols} declared columns.",
                        file=rel, line=row_line,
                        hint="Verify whether trailing cells are intentionally empty or a '&' / \\multicolumn was omitted.",
                    ))
                prev_had_multirow = bool(re.search(r"\\multirow\b", row_text))

        # 4. Figure file existence & engine compatibility check
        for call in iter_command_calls(masked, ("includegraphics",), max_opt=1, max_req=1):
            if not call["args"]:
                continue
            fig_ref = call["args"][0].strip().strip('"')
            if not fig_ref or "\\" in fig_ref or "#" in fig_ref:
                continue
            fig_path = Path(fig_ref)
            found_file: Path | None = None
            search_bases = [path.parent, project.resolve()] + graphics_dirs
            candidates = [fig_ref] if fig_path.suffix else [fig_ref + ext for ext in IMAGE_EXTS] + [fig_ref]
            for base in search_bases:
                for cand_name in candidates:
                    cand = (base / cand_name).resolve()
                    if cand.is_file() and is_within(cand, project):
                        found_file = cand
                        break
                if found_file:
                    break
            if found_file is None:
                issues.append(issue(
                    "error", "missing_figure",
                    f"Included figure '{fig_ref}' not found in project or graphicspath.",
                    file=rel, line=call["line"],
                    hint="Verify filename, case sensitivity, extension, or \\graphicspath.",
                ))
            else:
                suf = found_file.suffix.lower()
                if suf in UNSUPPORTED_NATIVE_IMG_EXTS:
                    issues.append(issue(
                        "error", "unsupported_figure_format",
                        f"Figure '{fig_ref}' uses format '{suf}' which TeX engines cannot embed directly.",
                        file=rel, line=call["line"],
                        hint="Convert to PDF (vector) or PNG/JPG (raster) and update \\includegraphics.",
                    ))
                elif suf == ".eps" and engine == "pdflatex":
                    issues.append(issue(
                        "warning", "eps_with_pdflatex",
                        f"EPS figure '{fig_ref}' under pdflatex requires epstopdf/shell conversion.",
                        file=rel, line=call["line"],
                        hint="Verify epstopdf works with -no-shell-escape or prefer a PDF/PNG version if available.",
                    ))

    return {"table_count": table_count, "figure_count": figure_count}, issues


# ---------------------------------------------------------------------------
# Direction 4: Citations, BibTeX & Cross-Reference Graph Auditor
# ---------------------------------------------------------------------------

def audit_citations_and_refs(
    project: Path,
    closure: dict[Path, str],
    all_sources: dict[Path, str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []

    # 1. Parse all reachable .bib files (fallback: any local .bib if none explicitly resolved)
    bib_paths = [p for p in sorted(closure) if p.suffix.lower() == ".bib"]
    unlinked_bibs = [p for p in sorted(all_sources) if p.suffix.lower() == ".bib" and p not in bib_paths]

    bib_entries_by_lower: dict[str, dict[str, Any]] = {}
    bib_keys_exact: list[str] = []
    bib_entry_count = 0

    for bp in bib_paths:
        rel = relative_display(bp, project)
        parsed = parse_bib_text(closure[bp], filename=rel)
        bib_entry_count += len(parsed["entries"])
        for entry in parsed["entries"]:
            kl = entry["key"].lower()
            if kl in bib_entries_by_lower:
                prev = bib_entries_by_lower[kl]
                if prev["file"] != rel:
                    issues.append(issue(
                        "error", "duplicate_bib_key",
                        f"Duplicate BibTeX key '{entry['key']}' in {rel}:{entry['line']} (also defined in {prev['file']}:{prev['line']}).",
                        file=rel, line=entry["line"],
                    ))
            else:
                bib_entries_by_lower[kl] = entry
                bib_keys_exact.append(entry["key"])
        for dup in parsed["duplicates"]:
            issues.append(issue(
                "error", "duplicate_bib_key",
                f"Duplicate BibTeX key '{dup['key']}' at line {dup['line']} (first at line {dup['first_line']}).",
                file=rel, line=dup["line"],
                hint="Deduplicate or reconcile the repeated key without dropping verified citations.",
            ))
        for err in parsed["syntax_errors"]:
            issues.append(issue(
                "error", "bib_syntax_error",
                err["message"], file=rel, line=err["line"],
            ))
        for sp in parsed["unescaped_specials"]:
            issues.append(issue(
                "warning", "bib_unescaped_special",
                f"Unescaped '{sp['char']}' in BibTeX field '{sp['field']}' of '{sp['key']}'.",
                file=rel, line=sp["line"],
                hint=f"Escape as '\\{sp['char']}' to avoid alignment/comment errors in generated .bbl.",
            ))
        for mf in parsed["missing_required_fields"]:
            issues.append(issue(
                "warning", "bib_missing_field",
                f"@{mf['type']}{{{mf['key']}}} is missing standard required field(s): {', '.join(mf['missing'])}.",
                file=rel, line=mf["line"],
                hint="Fill only from authoritative source records; do not fabricate bibliographic metadata.",
            ))
        for ph in parsed["placeholders"]:
            issues.append(issue(
                "warning", "bib_placeholder",
                f"Placeholder value in '{ph['key']}.{ph['field']}': {ph['value']!r}.",
                file=rel, line=ph["line"],
            ))

    # 2. Extract all citations, labels, and cross-references across TeX closure
    citations: list[dict[str, Any]] = []
    labels: dict[str, list[dict[str, Any]]] = {}
    refs: list[dict[str, Any]] = []
    manual_bibitems: set[str] = set()

    for path in sorted(closure):
        if path.suffix.lower() not in {".tex", ".ltx"}:
            continue
        rel = relative_display(path, project)
        masked = mask_verbatim_and_comments(closure[path])

        # Manual \bibitem[opt]{key}
        for call in iter_command_calls(masked, ("bibitem",), max_opt=1, max_req=1):
            if call["args"]:
                manual_bibitems.add(call["args"][0].strip().lower())

        # Citations (may have up to 2 optional args like \parencite[see][p. 4]{key1,key2})
        for call in iter_command_calls(masked, CITE_COMMANDS, max_opt=2, max_req=1):
            if not call["args"]:
                continue
            for raw_key in call["args"][0].split(","):
                k = raw_key.strip()
                if k and k != "*" and "\\" not in k:
                    citations.append({"key": k, "file": rel, "line": call["line"], "cmd": call["command"]})

        # Labels
        for call in iter_command_calls(masked, ("label",), max_opt=0, max_req=1):
            if call["args"]:
                lbl = call["args"][0].strip()
                if lbl and "\\" not in lbl:
                    labels.setdefault(lbl, []).append({"file": rel, "line": call["line"]})

        # References
        for call in iter_command_calls(masked, REF_COMMANDS, max_opt=0, max_req=1):
            if not call["args"]:
                continue
            for raw_r in call["args"][0].split(","):
                r = raw_r.strip()
                if r and "\\" not in r:
                    refs.append({"target": r, "file": rel, "line": call["line"], "cmd": call["command"]})

    # Check undefined citations + fuzzy suggestions
    known_cite_keys_lower = set(bib_entries_by_lower.keys()) | manual_bibitems
    cited_lower: set[str] = set()
    reported_undef_cites: set[str] = set()
    for c in citations:
        kl = c["key"].lower()
        cited_lower.add(kl)
        if kl not in known_cite_keys_lower and c["key"] not in reported_undef_cites:
            reported_undef_cites.add(c["key"])
            suggestions = difflib.get_close_matches(c["key"], bib_keys_exact, n=3, cutoff=0.6)
            # Also check exact case-insensitive typo when bib_keys exist
            hint = (
                f"Did you mean: {', '.join(suggestions)}?"
                if suggestions
                else "Add the verified entry to the .bib file or check the citation key (do not invent metadata)."
            )
            issues.append(issue(
                "error", "undefined_citation",
                f"Citation key '{c['key']}' (\\{c['cmd']}) is not defined in any reachable .bib file or \\bibitem.",
                file=c["file"], line=c["line"], hint=hint,
                extra={"suggestions": suggestions} if suggestions else None,
            ))

    # Check duplicate labels
    for lbl, locs in sorted(labels.items()):
        if len(locs) > 1:
            loc_str = ", ".join(f"{x['file']}:{x['line']}" for x in locs)
            issues.append(issue(
                "error", "duplicate_label",
                f"Label '{lbl}' is defined {len(locs)} times: {loc_str}.",
                file=locs[1]["file"], line=locs[1]["line"],
                hint="Rename duplicate labels and update corresponding \\ref/\\eqref/\\cref calls.",
            ))

    # Check undefined cross-references + fuzzy suggestions
    all_label_names = sorted(labels.keys())
    referenced_labels: set[str] = set()
    reported_undef_refs: set[str] = set()
    for r in refs:
        t = r["target"]
        referenced_labels.add(t)
        if t not in labels and t not in reported_undef_refs:
            reported_undef_refs.add(t)
            suggestions = difflib.get_close_matches(t, all_label_names, n=3, cutoff=0.6)
            hint = (
                f"Closest defined label(s): {', '.join(suggestions)}."
                if suggestions
                else "Verify the exact \\label name or whether the referenced section/figure/table exists."
            )
            issues.append(issue(
                "error", "undefined_reference",
                f"Reference target '{t}' (\\{r['cmd']}) has no matching \\label in the reachable project.",
                file=r["file"], line=r["line"], hint=hint,
                extra={"suggestions": suggestions} if suggestions else None,
            ))

    unused_bib_keys = [
        e["key"] for kl, e in bib_entries_by_lower.items() if kl not in cited_lower
    ]
    unreferenced_labels = [lbl for lbl in all_label_names if lbl not in referenced_labels]

    stats = {
        "bib_files": [relative_display(p, project) for p in bib_paths],
        "unlinked_bib_files": [relative_display(p, project) for p in unlinked_bibs],
        "bib_entry_count": bib_entry_count,
        "manual_bibitem_count": len(manual_bibitems),
        "unique_cited_keys": len(cited_lower),
        "undefined_citation_count": len(reported_undef_cites),
        "unused_bib_entry_count": len(unused_bib_keys),
        "unused_bib_sample": unused_bib_keys[:10],
        "label_count": len(labels),
        "unique_ref_count": len(referenced_labels),
        "undefined_ref_count": len(reported_undef_refs),
        "unreferenced_label_count": len(unreferenced_labels),
    }
    return stats, issues


# ---------------------------------------------------------------------------
# CLI Entry Point & Compact Summary Printer
# ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="LaTeX project directory to audit (defaults to --input)")
    parser.add_argument("--input", type=Path, help="Optional raw case input directory for inventory")
    parser.add_argument("--main", help="Optional root .tex file relative to --project")
    parser.add_argument("--engine", choices=("auto", "pdflatex", "xelatex", "lualatex", "tectonic"), default="auto")
    parser.add_argument("--case", type=Path, help="Optional case.json to inspect output_contract")
    parser.add_argument("--output", type=Path, help="Optional output directory (used with --init-checkpoint)")
    parser.add_argument("--init-checkpoint", action="store_true", help="Create non-overwriting early partial result.json if absent")
    parser.add_argument("--report", type=Path, help="Path to write full JSON audit report")
    parser.add_argument("--json", action="store_true", help="Print full JSON to stdout instead of compact summary")
    return parser.parse_args(argv)


def format_compact_summary(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("=== LaTeX Pre-Flight Audit Summary ===")
    tc = report["toolchain"]
    avail_tex = [t for t in ("pdflatex", "xelatex", "lualatex", "tectonic") if tc["tools_available"].get(t)]
    avail_bib = [t for t in ("bibtex", "bibtex8", "biber", "makeindex") if tc["tools_available"].get(t)]
    avail_pdf = [t for t in ("pdftotext", "pdfinfo", "pdffonts", "pdftoppm") if tc["tools_available"].get(t)]
    lines.append(f"Toolchain : engines={avail_tex or ['NONE']} | bib={avail_bib or ['NONE']} | pdf={avail_pdf or ['NONE']}")

    if report.get("case"):
        c = report["case"]
        lines.append(f"Case      : id={c.get('case_id')} | required_fields={c.get('required_fields')}")

    proj = report.get("project") or {}
    if proj.get("tex_root"):
        eng_ok = "OK" if proj.get("recommended_engine_available") else "MISSING!"
        lines.append(
            f"Project   : root={proj['tex_root']} | engine={proj['recommended_engine']} ({eng_ok}) "
            f"| bib={proj.get('bibliography_backend') or 'none'} | reachable={len(proj.get('reachable_files', []))} files"
        )
        lines.append(f"EngineWhy : {proj.get('engine_reason')}")
    elif proj.get("tex_root_note"):
        lines.append(f"Project   : no TeX root yet ({proj['tex_root_note']})")

    inv = report.get("input_inventory")
    if inv:
        non_empty = [f"{k}={len(v)}" for k, v in inv.items() if v]
        lines.append(f"Inputs    : {', '.join(non_empty)}")

    errs = [x for x in report["issues"] if x["severity"] == "error"]
    warns = [x for x in report["issues"] if x["severity"] == "warning"]
    lines.append(f"Findings  : {len(errs)} error(s), {len(warns)} warning(s)")

    if errs:
        lines.append("--- Blocking / Static Errors (fix before compiling) ---")
        for item in errs[:15]:
            loc = f"{item['file']}:{item['line']}" if item.get("file") and item.get("line") else (item.get("file") or "-")
            lines.append(f"  [E][{item['category']}] {loc} — {item['message']}")
            if item.get("hint"):
                lines.append(f"      -> {item['hint']}")
        if len(errs) > 15:
            lines.append(f"  ... (+{len(errs) - 15} more errors in JSON report)")

    if warns:
        lines.append("--- Warnings ---")
        for item in warns[:10]:
            loc = f"{item['file']}:{item['line']}" if item.get("file") and item.get("line") else (item.get("file") or "-")
            lines.append(f"  [W][{item['category']}] {loc} — {item['message']}")
        if len(warns) > 10:
            lines.append(f"  ... (+{len(warns) - 10} more warnings in JSON report)")

    if report.get("report_path"):
        lines.append(f"FullJSON  : {report['report_path']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    project_dir = (args.project or args.input)
    if not project_dir:
        print("ERROR: provide --project and/or --input", file=sys.stderr)
        return 2
    project_dir = project_dir.expanduser().resolve()
    if not project_dir.is_dir():
        print(f"ERROR: directory does not exist: {project_dir}", file=sys.stderr)
        return 2

    toolchain = probe_toolchain()
    report: dict[str, Any] = {
        "schema_version": 2,
        "toolchain": toolchain,
        "case": None,
        "result_checkpoint": "not_requested",
        "input_inventory": classify_files(args.input.expanduser().resolve()) if args.input and args.input.expanduser().is_dir() else classify_files(project_dir),
        "project": {},
        "template": {},
        "tables_and_floats": {},
        "citations_and_refs": {},
        "issues": [],
        "error_count": 0,
        "warning_count": 0,
    }

    if args.case and args.case.expanduser().is_file():
        case_sum = summarize_case(args.case.expanduser().resolve())
        report["case"] = {k: v for k, v in case_sum.items() if k != "raw_case"}
        if args.init_checkpoint and args.output:
            out_dir = args.output.expanduser().resolve()
            out_dir.mkdir(parents=True, exist_ok=True)
            report["result_checkpoint"] = maybe_write_checkpoint(case_sum, out_dir)

    all_sources = read_tex_sources(project_dir)
    issues: list[dict[str, Any]] = []
    try:
        main_path, root_notes = locate_root(project_dir, all_sources, args.main)
        closure, unresolved_inc = dependency_closure(main_path, project_dir, all_sources)
        engine, engine_reason = select_engine(main_path, closure, args.engine)
        aux_tools = detect_bib_and_aux_tools(closure)

        engine_avail = toolchain["tools_available"].get(engine, False)
        bib_backend = aux_tools["backend"]
        bib_avail = toolchain["tools_available"].get(bib_backend, False) if bib_backend else True

        report["project"] = {
            "project_dir": str(project_dir),
            "tex_root": relative_display(main_path, project_dir),
            "root_notes": root_notes,
            "recommended_engine": engine,
            "engine_reason": engine_reason,
            "recommended_engine_available": engine_avail,
            "bibliography_backend": bib_backend,
            "bibliography_reason": aux_tools["backend_reason"],
            "bibliography_tool_available": bib_avail,
            "multi_bib_packages": aux_tools["multi_bib_packages"],
            "needs_index": aux_tools["needs_index"],
            "needs_glossary": aux_tools["needs_glossary"],
            "reachable_files": sorted(relative_display(p, project_dir) for p in closure),
            "unresolved_includes": unresolved_inc,
        }

        if not engine_avail:
            issues.append(issue(
                "error", "missing_engine",
                f"Recommended TeX engine '{engine}' is not installed on PATH.",
                hint="Record exact blocker evidence or check whether the case permits an installed alternative engine.",
            ))
        if bib_backend and not bib_avail:
            issues.append(issue(
                "error", "missing_bib_tool",
                f"Required bibliography tool '{bib_backend}' is not installed on PATH.",
                hint="Record exact blocker evidence; do not substitute bibtex for a biber-configured project.",
            ))
        for inc in unresolved_inc:
            issues.append(issue(
                "error", "missing_included_file",
                f"Included file '{inc['target']}' (\\{inc['command']}) not found in project.",
                file=inc["file"], line=inc["line"],
                hint="Check relative path, filename case, or restore missing source/bib file.",
            ))

        template_info, tpl_issues = audit_template_and_packages(main_path, project_dir, closure, engine)
        report["template"] = template_info
        issues.extend(tpl_issues)

        issues.extend(audit_structure_and_math(project_dir, closure))

        tf_stats, tf_issues = audit_tables_and_floats(project_dir, closure, engine)
        report["tables_and_floats"] = tf_stats
        issues.extend(tf_issues)

        cr_stats, cr_issues = audit_citations_and_refs(project_dir, closure, all_sources)
        report["citations_and_refs"] = cr_stats
        issues.extend(cr_issues)

    except ValueError as exc:
        report["project"] = {
            "project_dir": str(project_dir),
            "tex_root": None,
            "tex_root_note": str(exc),
        }

    # Deduplicate & sort issues (errors first, then warnings, then info)
    sev_rank = {"error": 0, "warning": 1, "info": 2}
    seen_keys: set[tuple[Any, ...]] = set()
    deduped: list[dict[str, Any]] = []
    for item in sorted(issues, key=lambda x: (sev_rank.get(x["severity"], 9), x.get("file") or "", x.get("line") or 0)):
        k = (item["severity"], item["category"], item.get("file"), item.get("line"), item["message"])
        if k not in seen_keys:
            seen_keys.add(k)
            deduped.append(item)

    report["issues"] = deduped
    report["error_count"] = sum(1 for x in deduped if x["severity"] == "error")
    report["warning_count"] = sum(1 for x in deduped if x["severity"] == "warning")

    if args.report:
        rpath = args.report.expanduser().resolve()
        write_json_atomic(rpath, report)
        report["report_path"] = str(rpath)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_compact_summary(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
