#!/usr/bin/env python3
"""Cascade-aware multi-pass LaTeX build engine, environment provenance lockfile,
PDF post-flight inspector, and clean reproducibility verifier.

Standard library only (Python 3.9+). Never edits manuscript sources.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True
import tempfile
import time
from typing import Any, Iterable

from tex_core import (
    STATE_SUFFIXES,
    collect_project_files,
    dependency_closure,
    detect_bib_and_aux_tools,
    has_pdf_eof,
    has_pdf_header,
    hash_file,
    hash_tree,
    is_within,
    locate_root,
    read_tex_sources,
    relative_display,
    select_engine,
    write_json_atomic,
)


FILE_LINE_ERROR_RE = re.compile(
    r"^(?P<file>(?:[A-Za-z]:[\\/][^:]*|\.?\.?[\\/][^:\n]+|[^:\s\n]+\.[A-Za-z0-9]{1,6})):(?P<line>\d+):\s*(?P<message>.*)$"
)
CITATION_WARN_RE = re.compile(
    r"LaTeX Warning: Citation [`'\u2018](?P<key>.+?)['\u2019] on page (?P<page>\S+) undefined on input line (?P<line>\d+)"
)
REFERENCE_WARN_RE = re.compile(
    r"LaTeX Warning: Reference [`'\u2018](?P<key>.+?)['\u2019] on page (?P<page>\S+) undefined on input line (?P<line>\d+)"
)
OVERFULL_RE = re.compile(
    r"^(?P<kind>Overfull|Underfull) \\(?P<axis>[hv])box \((?P<pts>[0-9.]+)pt too (?:wide|high)\).*?(?:at lines? (?P<lines>\d+(?:--\d+)?))?"
)
MISSING_CHAR_RE = re.compile(r"Missing character: There is no (?P<char>.+?) in font (?P<font>.+?)!")
DOC_CLASS_RE = re.compile(r"^Document Class:\s+(?P<name>\S+)\s+(?P<rest>.*)$")
PKG_VER_RE = re.compile(r"^Package:\s+(?P<name>\S+)\s+(?P<rest>.*)$")
DATE_VER_RE = re.compile(r"(?P<date>\d{4}/\d{2}/\d{2})\s*(?P<ver>v?\S+)?\s*(?P<desc>.*)")

RERUN_MARKERS = (
    "Rerun to get",
    "Rerun LaTeX",
    "rerun LaTeX",
    "Please rerun",
    "Label(s) may have changed",
    "There were undefined references",
    "Rerun to get cross-references right",
    "Rerun to get outlines right",
    "undefined on input line",
)

RAW_LATEX_LEAK_RE = re.compile(
    r"(?:\\(?:textbf|textit|emph|cite|citep|citet|ref|eqref|cref|label|begin|end|section|subsection|caption|includegraphics)\b|\$\$)"
)

PROTECTED_CLEAN_DIRS = frozenset({"/", "/app", "/app/output", "/app/work", "/input", "/tmp"})


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path, help="Editable LaTeX project directory")
    parser.add_argument("--main", help="Root .tex file relative to --project")
    parser.add_argument("--build-dir", required=True, type=Path, help="Isolated directory for compiler outputs")
    parser.add_argument("--report", required=True, type=Path, help="Output JSON build report path")
    parser.add_argument(
        "--engine",
        choices=("auto", "pdflatex", "xelatex", "lualatex", "tectonic"),
        default="auto",
        help="TeX engine (auto honors %% !TEX directives and class/package/CJK evidence)",
    )
    parser.add_argument("--max-passes", type=int, default=6, help="Maximum TeX engine passes (1-15)")
    parser.add_argument("--timeout", type=int, default=120, help="Per-command timeout in seconds")
    parser.add_argument("--total-timeout", type=int, default=300, help="Total build wall-clock timeout in seconds")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Require pristine source tree (no stale aux) and safely clear isolated --build-dir before building",
    )
    parser.add_argument(
        "--deterministic",
        action="store_true",
        help="Set SOURCE_DATE_EPOCH=0 and FORCE_SOURCE_DATE=1 for deterministic PDF timestamps",
    )
    parser.add_argument(
        "--verify-repro",
        action="store_true",
        help="Run a second clean build in a temp directory to compare byte/page/text reproducibility",
    )
    parser.add_argument(
        "--render-pages",
        action="store_true",
        help="Render high-risk and key PDF pages to PNG under <build-dir>/previews when pdftoppm/fitz is available",
    )
    parser.add_argument("--max-render-pages", type=int, default=6, help="Maximum pages to render with --render-pages")
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    args = parser.parse_args(argv)
    if not (1 <= args.max_passes <= 15):
        parser.error("--max-passes must be between 1 and 15")
    if args.timeout < 1 or args.total_timeout < 1:
        parser.error("--timeout and --total-timeout must be positive")
    return args


def safe_clear_build_dir(build_dir: Path, project: Path) -> list[str]:
    """Safely clear an isolated build directory without ever touching source trees or system roots."""
    b_res = build_dir.resolve()
    p_res = project.resolve()
    if b_res == p_res or is_within(p_res, b_res):
        raise ValueError("--build-dir must not be or contain --project")
    if str(b_res).replace("\\", "/").rstrip("/") in PROTECTED_CLEAN_DIRS or b_res.parent == b_res:
        raise ValueError(f"--clean refuses to clear protected top-level directory: {b_res}")
    if not b_res.exists():
        b_res.mkdir(parents=True, exist_ok=True)
        return []
    if not b_res.is_dir():
        raise ValueError(f"--build-dir exists and is not a directory: {b_res}")

    # Refuse if build_dir appears to hold editable LaTeX sources
    for child in b_res.rglob("*"):
        if child.is_file() and child.suffix.lower() in {".tex", ".ltx", ".bib", ".cls", ".sty"}:
            raise ValueError(
                f"--clean refuses to clear --build-dir because it contains source file: {child.name}"
            )
    cleared: list[str] = []
    for entry in list(b_res.iterdir()):
        cleared.append(entry.name)
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    return cleared


def generated_state_hash(build_dir: Path) -> tuple[str, int, dict[str, str]]:
    """Hash generated auxiliary state files that drive multi-pass convergence."""
    per_file: dict[str, str] = {}
    paths = [
        p for p in build_dir.rglob("*")
        if p.is_file()
        and any(p.name.endswith(suf) for suf in STATE_SUFFIXES)
        and not p.name.endswith((".fls", ".blg", ".ilg", ".fdb_latexmk", ".synctex.gz", ".synctex"))
    ]
    digest = hashlib.sha256()
    for p in sorted(paths, key=lambda x: relative_display(x, build_dir)):
        rel = relative_display(p, build_dir)
        fh = hash_file(p) or ""
        per_file[rel] = fh
        digest.update(rel.encode("utf-8", errors="replace"))
        digest.update(bytes.fromhex(fh))
    return digest.hexdigest(), len(paths), per_file


def make_tex_env(project: Path, deterministic: bool) -> dict[str, str]:
    env = os.environ.copy()
    p_str = str(project.resolve())
    p_rec = p_str + "//"
    for var in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS"):
        old = env.get(var, "")
        # Root first, then recursive project subdirectories, then standard TeX paths (trailing sep)
        env[var] = p_str + os.pathsep + p_rec + os.pathsep + old
    if deterministic:
        env["SOURCE_DATE_EPOCH"] = "0"
        env["FORCE_SOURCE_DATE"] = "1"
    return env


def run_cmd(
    argv: list[str],
    cwd: Path,
    log_dir: Path,
    timeout: int,
    env: dict[str, str],
    stage: str,
    seq: list[int],
) -> dict[str, Any]:
    seq[0] += 1
    out_log = log_dir / f"cmd-{seq[0]:02d}-{stage}.log"
    rec: dict[str, Any] = {
        "stage": stage,
        "argv": argv,
        "cwd": str(cwd),
        "output_log": str(out_log),
        "exit_code": None,
        "seconds": None,
    }
    t0 = time.monotonic()
    try:
        with out_log.open("wb") as handle:
            proc = subprocess.run(
                argv,
                cwd=str(cwd),
                env=env,
                stdout=handle,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
            )
        rec["exit_code"] = proc.returncode
    except subprocess.TimeoutExpired:
        rec["exit_code"] = 124
        rec["failure"] = f"Command exceeded timeout ({timeout}s)"
    except OSError as exc:
        rec["exit_code"] = 127
        rec["failure"] = f"{type(exc).__name__}: {exc}"
    rec["seconds"] = round(time.monotonic() - t0, 3)
    return rec


# ---------------------------------------------------------------------------
# 79-Column Unwrapping, File-Stack & Cascade-Aware TeX Log Analyzer
# ---------------------------------------------------------------------------

def unwrap_tex_log_lines(raw_lines: list[str]) -> list[str]:
    """Rejoin TeX's 79-column hard-wrapped lines so long warnings/messages match cleanly."""
    unwrapped: list[str] = []
    i = 0
    n = len(raw_lines)
    while i < n:
        cur = raw_lines[i]
        # TeX wraps lines at exactly 79 bytes; join when wrapped mid-message
        while len(cur) == 79 and i + 1 < n:
            nxt = raw_lines[i + 1]
            if not nxt or nxt.startswith(("!", "LaTeX ", "Package ", "Class ", "Overfull ", "Underfull ", "Document Class:", "[")):
                break
            cur += nxt
            i += 1
        # Also join LaTeX/Package multi-line continuation warnings
        if cur.startswith(("LaTeX Warning:", "Package ", "Class ")):
            while i + 1 < n and (
                re.match(r"^(?:\([A-Za-z0-9_-]+\)\s+|\s{4,})\S", raw_lines[i + 1])
                or raw_lines[i + 1].lstrip().startswith("undefined on input line")
            ):
                nxt = raw_lines[i + 1].strip()
                nxt = re.sub(r"^\([A-Za-z0-9_-]+\)\s+", "", nxt)
                cur = cur + " " + nxt
                i += 1
        unwrapped.append(cur)
        i += 1
    return unwrapped


def classify_tex_message(message: str) -> tuple[str, str]:
    low = message.lower()
    if re.search(r"file [`'\u2018].+?\.cls['\u2019] not found", low):
        return "missing_class", "Restore the required template .cls file and verify TEXINPUTS/case sensitivity."
    if re.search(r"file [`'\u2018].+?\.sty['\u2019] not found", low):
        return "missing_package", "Check if the package is installed via kpsewhich or whether the template provides an alternative."
    if "font" in low and any(k in low for k in ("not found", "cannot be", "cannot find", "not loadable", "missing character")):
        return "missing_font", "Inspect exact font family name, installed system fonts (fc-list), and engine (xelatex/lualatex)."
    if "option clash" in low:
        return "package_option_clash", "Pass unified options via \\PassOptionsToPackage before \\documentclass or consolidate \\usepackage calls."
    if "already defined" in low:
        return "command_redefinition", "Locate both definitions; avoid overriding template macros globally."
    if "undefined control sequence" in low:
        return "undefined_command", "Inspect the exact macro token at the reported line and verify preceding package/class loads."
    if re.search(r"environment .+ undefined", low):
        return "undefined_environment", "Check environment spelling and required package/class definition."
    if "extra alignment tab" in low or "misplaced \\noalign" in low:
        return "table_alignment", "Verify column count, '&' separators, \\multicolumn spans, and row terminators in the table."
    if any(k in low for k in ("missing $ inserted", "missing } inserted", "missing { inserted", "extra }", "runaway argument", "file ended while scanning")):
        return "syntax_or_math_delimiter", "Fix the earliest unmatched brace, math delimiter, or unclosed argument first."
    if "citation" in low and "undefined" in low:
        return "undefined_citation", "Check citation key spelling against .bib entries and ensure bibliography + follow-up passes ran."
    if "reference" in low and "undefined" in low:
        return "undefined_reference", "Verify \\label name and uniqueness, then rerun engine passes."
    if "multiply-defined" in low or "multiply defined" in low:
        return "duplicate_label", "Deduplicate repeated \\label definitions."
    if "not found" in low and "file" in low:
        return "missing_file", "Check referenced path, extension, case sensitivity, and \\graphicspath."
    if low.startswith(("overfull", "underfull")):
        return "layout", "Inspect rendered page; adjust wrapping/column widths/equation breaks rather than global scaling."
    return "tex_diagnostic", "Read surrounding log context and source excerpt; fix the earliest independent cause."


def read_source_excerpt(project: Path, file_ref: str | None, line_no: int | None) -> str | None:
    if not file_ref or not line_no or line_no < 1:
        return None
    cand = Path(file_ref)
    if not cand.is_absolute():
        cand = (project / cand).resolve()
    if not cand.is_file() or not is_within(cand, project):
        return None
    try:
        lines = cand.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    lo = max(1, line_no - 1)
    hi = min(len(lines), line_no + 1)
    parts = [f"{ln}: {lines[ln - 1][:140]}" for ln in range(lo, hi + 1)]
    return " | ".join(parts)


def _update_file_stack(line: str, stack: list[str]) -> None:
    """Best-effort tracking of TeX's '(' file opening and ')' closing markers."""
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == "(":
            m = re.match(r"\((?:\"([^\"]+)\"|([^\s()]+))", line[i:])
            if m:
                fname = m.group(1) or m.group(2)
                if any(fname.lower().endswith(ext) for ext in (".tex", ".ltx", ".cls", ".sty", ".bbl", ".aux", ".def", ".clo")):
                    stack.append(fname)
                    i += m.end()
                    continue
        elif ch == ")" and stack:
            stack.pop()
        i += 1


def _parse_ver_line(name: str, rest: str) -> dict[str, str]:
    m = DATE_VER_RE.match(rest.strip())
    if m:
        return {
            "name": name,
            "date": m.group("date"),
            "version": (m.group("ver") or "").strip(),
            "description": m.group("desc").strip()[:120],
        }
    return {"name": name, "date": "", "version": "", "description": rest.strip()[:120]}


def analyze_tex_log(log_path: Path, project: Path) -> dict[str, Any]:
    if not log_path.is_file():
        return {
            "engine_version": None,
            "document_classes": [],
            "packages": [],
            "diagnostics": [{
                "severity": "error", "category": "missing_log", "file": None, "line": None,
                "message": "TeX engine did not produce its expected .log file.",
                "next_check": "Inspect the command stdout/stderr log for startup failure.",
                "is_cascade": False,
            }],
            "error_count": 1,
            "warning_count": 0,
            "rerun_required": False,
            "cross_reference_issues": [],
            "layout_warnings": [],
            "font_warnings": [],
        }

    raw_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    lines = unwrap_tex_log_lines(raw_lines)
    engine_version = lines[0].strip() if lines and lines[0].startswith("This is ") else None

    doc_classes: list[dict[str, str]] = []
    packages: list[dict[str, str]] = []
    seen_pkgs: set[str] = set()
    diagnostics: list[dict[str, Any]] = []
    cross_ref_issues: list[dict[str, Any]] = []
    layout_warnings: list[dict[str, Any]] = []
    font_warnings: list[dict[str, Any]] = []
    seen_diag: set[tuple[Any, ...]] = set()
    file_stack: list[str] = []
    current_page = 1

    def add_diag(item: dict[str, Any]) -> None:
        key = (item["severity"], item["category"], item.get("file"), item.get("line"), item["message"])
        if key not in seen_diag:
            seen_diag.add(key)
            diagnostics.append(item)

    def make_diag(sev: str, msg: str, fpath: str | None = None, ln: int | None = None, ctx: str | None = None) -> dict[str, Any]:
        cat, hint = classify_tex_message(msg)
        active_file = fpath or (file_stack[-1] if file_stack else None)
        d: dict[str, Any] = {
            "severity": sev,
            "category": cat,
            "file": active_file,
            "line": ln,
            "message": msg.strip()[:300],
            "next_check": hint,
            "is_cascade": False,
        }
        if ctx:
            d["context"] = ctx[:240]
        excerpt = read_source_excerpt(project, active_file, ln)
        if excerpt:
            d["source_excerpt"] = excerpt
        return d

    for idx, raw in enumerate(lines):
        line = raw.strip()
        # Track approximate page shipouts like [1] [2{...}]
        for pm in re.finditer(r"\[(\d+)(?:[\s{}\]])", raw):
            try:
                pnum = int(pm.group(1))
                if current_page <= pnum <= current_page + 5:
                    current_page = pnum
            except ValueError:
                pass
        _update_file_stack(raw, file_stack)

        # Provenance extraction: Document Class & Package versions
        mc = DOC_CLASS_RE.match(line)
        if mc:
            doc_classes.append(_parse_ver_line(mc.group("name"), mc.group("rest")))
            continue
        mp = PKG_VER_RE.match(line)
        if mp:
            pname = mp.group("name")
            if pname not in seen_pkgs:
                seen_pkgs.add(pname)
                packages.append(_parse_ver_line(pname, mp.group("rest")))
            continue

        # 1. File:line: error
        mf = FILE_LINE_ERROR_RE.match(line)
        if mf:
            ctx_lines = [lines[j].strip() for j in range(idx + 1, min(idx + 5, len(lines))) if lines[j].strip()]
            d = make_diag("error", mf.group("message"), mf.group("file"), int(mf.group("line")), " | ".join(ctx_lines[:3]) if ctx_lines else None)
            add_diag(d)
            continue

        # 2. Classic ! error
        if line.startswith("!"):
            ctx_lines = [lines[j].strip() for j in range(idx + 1, min(idx + 5, len(lines))) if lines[j].strip()]
            ln_no = None
            for c in ctx_lines:
                lm = re.match(r"l\.(\d+)\b", c)
                if lm:
                    ln_no = int(lm.group(1))
                    break
            d = make_diag("error", line.lstrip("! "), None, ln_no, " | ".join(ctx_lines[:3]) if ctx_lines else None)
            add_diag(d)
            continue

        # 3. Missing included TeX file (TeX returns exit 0 on \include of missing file!)
        if re.match(r"No file\s+.+?\.(?:tex|ltx)\.", line, re.IGNORECASE):
            d = make_diag("error", line)
            d["category"] = "missing_included_source"
            d["next_check"] = "Restore the missing included TeX file and verify its case-sensitive path."
            add_diag(d)
            continue

        # 4. Missing generated index/glossary
        if re.match(r"No file\s+.+?\.(?:ind|gls|acr|nls)\.", line, re.IGNORECASE):
            d = make_diag("warning", line)
            d["category"] = "missing_generated_index"
            d["next_check"] = "Run makeindex/makeglossaries and recompile if an index or glossary is required."
            add_diag(d)
            continue

        # 5. Citation & Reference warnings
        m_cite = CITATION_WARN_RE.search(line)
        if m_cite:
            d = make_diag("warning", line, ln=int(m_cite.group("line")))
            d["key"] = m_cite.group("key")
            d["page"] = m_cite.group("page")
            add_diag(d)
            continue
        m_ref = REFERENCE_WARN_RE.search(line)
        if m_ref:
            d = make_diag("warning", line, ln=int(m_ref.group("line")))
            d["key"] = m_ref.group("key")
            d["page"] = m_ref.group("page")
            add_diag(d)
            cross_ref_issues.append(d)
            continue
        if "Warning:" in line and re.search(r"\bmultiply[- ]defined\b", line, re.IGNORECASE):
            d = make_diag("warning", line)
            d["category"] = "duplicate_label"
            add_diag(d)
            cross_ref_issues.append(d)
            continue
        if "There were undefined references" in line or "Label(s) may have changed" in line:
            d = make_diag("warning", line)
            add_diag(d)
            if "undefined references" in line:
                cross_ref_issues.append(d)
            continue

        # 6. Missing characters / font warnings
        m_ch = MISSING_CHAR_RE.search(line)
        if m_ch:
            d = make_diag("warning", line)
            d["category"] = "missing_character"
            d["page"] = current_page
            d["next_check"] = "Character is missing from the selected font (will render blank/tofu); check Unicode font/CJK setup."
            add_diag(d)
            font_warnings.append(d)
            continue
        if "Font Warning:" in line and "undefined" in line.lower():
            d = make_diag("warning", line)
            d["category"] = "font_substitution"
            font_warnings.append(d)
            continue

        # 7. Overfull / Underfull boxes with exact pt overflow & page number
        m_ov = OVERFULL_RE.match(line)
        if m_ov:
            pts = float(m_ov.group("pts"))
            kind = m_ov.group("kind")
            axis = m_ov.group("axis")
            if kind == "Overfull":
                severity_tier = "severe" if pts >= 10.0 else "moderate" if pts >= 3.0 else "minor"
                lw = {
                    "kind": f"Overfull \\{axis}box",
                    "overflow_pt": round(pts, 2),
                    "tier": severity_tier,
                    "lines": m_ov.group("lines"),
                    "page": current_page,
                    "file": file_stack[-1] if file_stack else None,
                    "message": line[:220],
                }
                layout_warnings.append(lw)
            continue

        # 8. Missing file warning (e.g. image/bib)
        if re.search(r"LaTeX Warning: File [`'\u2018].+?['\u2019] not found", line):
            add_diag(make_diag("warning", line))

    # Cascade classification: group downstream symptoms under earliest independent root cause
    missing_dep_err = next((d for d in diagnostics if d["severity"] == "error" and d["category"] in {"missing_class", "missing_package"}), None)
    earliest_syntax_by_file: dict[str, int] = {}
    for d in diagnostics:
        if d["severity"] != "error":
            continue
        cat = d["category"]
        f_key = d.get("file") or ""
        ln = d.get("line") or 0
        if missing_dep_err and d is not missing_dep_err and cat in {"undefined_command", "undefined_environment"}:
            d["is_cascade"] = True
            d["probable_root_cause"] = missing_dep_err["message"]
        elif cat == "syntax_or_math_delimiter":
            prev_ln = earliest_syntax_by_file.get(f_key)
            if prev_ln is not None and ln > prev_ln and (ln - prev_ln) <= 30:
                d["is_cascade"] = True
                d["probable_root_cause"] = f"Earlier syntax/delimiter error near {f_key}:{prev_ln}"
            else:
                earliest_syntax_by_file[f_key] = ln

    rerun = any(marker in raw for marker in RERUN_MARKERS for raw in lines)
    independent_errors = [d for d in diagnostics if d["severity"] == "error" and not d.get("is_cascade")]
    return {
        "engine_version": engine_version,
        "document_classes": doc_classes,
        "packages": packages,
        "diagnostics": diagnostics[:500],
        "independent_root_causes": independent_errors[:100],
        "error_count": sum(1 for d in diagnostics if d["severity"] == "error"),
        "independent_error_count": len(independent_errors),
        "warning_count": sum(1 for d in diagnostics if d["severity"] == "warning"),
        "rerun_required": rerun,
        "cross_reference_issues": cross_ref_issues,
        "layout_warnings": sorted(layout_warnings, key=lambda x: -x["overflow_pt"]),
        "font_warnings": font_warnings,
    }


def analyze_blg(blg_path: Path) -> list[dict[str, Any]]:
    """Parse BibTeX/Biber .blg log for missing keys, repeated entries, and backend errors."""
    if not blg_path.is_file():
        return []
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw in blg_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        low = line.lower()
        sev: str | None = None
        if (
            "didn't find a database entry" in low
            or re.search(r"\bERROR\s+-", line)
            or line.startswith(("I found no ", "Repeated entry", "I couldn't open ", "You're missing a field", "Too many commas"))
        ):
            sev = "error"
        elif line.startswith(("WARN -", "Warning--")) or "was not found" in low:
            sev = "error" if "was not found" in low else "warning"
        if sev and (sev, line) not in seen:
            seen.add((sev, line))
            cat = "bibliography_tool"
            hint = "Inspect the .blg log and corresponding .bib entry."
            if "didn't find a database entry" in low or "was not found" in low:
                cat = "undefined_citation"
                hint = "Fix citation key typo or add verified record to .bib (never fabricate metadata)."
            elif "repeated entry" in low:
                cat = "duplicate_bib_entry"
                hint = "Deduplicate repeated BibTeX key in .bib."
            items.append({
                "severity": sev,
                "category": cat,
                "file": blg_path.name,
                "line": None,
                "message": line[:300],
                "next_check": hint,
                "is_cascade": False,
            })
    return items[:100]


def discover_bibtex_jobs(build_dir: Path, project: Path, job: str) -> list[str]:
    """Find active BibTeX jobs from current pass .fls recorder (resolving both PWD and build_dir)."""
    b_res = build_dir.resolve()
    p_res = project.resolve()
    main_aux = b_res / f"{job}.aux"
    recorder = b_res / f"{job}.fls"
    aux_paths: set[Path] = set()
    if recorder.is_file():
        pwd_dir = p_res
        for raw_line in recorder.read_text(encoding="utf-8", errors="replace").splitlines():
            if raw_line.startswith("PWD "):
                cand_pwd = Path(raw_line[4:].strip())
                if cand_pwd.is_dir():
                    pwd_dir = cand_pwd.resolve()
                continue
            if not raw_line.startswith("OUTPUT ") or not raw_line.endswith(".aux"):
                continue
            rel_str = raw_line[7:].strip()
            raw_p = Path(rel_str)
            cands = [raw_p] if raw_p.is_absolute() else [b_res / raw_p, pwd_dir / raw_p, p_res / raw_p]
            for c in cands:
                c_res = c.resolve()
                if is_within(c_res, b_res) and c_res.is_file():
                    aux_paths.add(c_res)
                    break
    elif main_aux.is_file():
        aux_paths.add(main_aux.resolve())
    elif not main_aux.exists():
        return [job]

    jobs: list[str] = []
    for aux in sorted(aux_paths):
        try:
            txt = aux.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "\\bibdata" in txt:
            rel = aux.relative_to(b_res).with_suffix("")
            jobs.append(rel.as_posix())
    return jobs


def extract_local_inputs_from_fls(fls_path: Path, project: Path) -> list[str]:
    if not fls_path.is_file():
        return []
    p_res = project.resolve()
    pwd_dir = p_res
    found: set[str] = set()
    for line in fls_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("PWD "):
            cp = Path(line[4:].strip())
            if cp.is_dir():
                pwd_dir = cp.resolve()
        elif line.startswith("INPUT "):
            raw = Path(line[6:].strip())
            cand = raw.resolve() if raw.is_absolute() else (pwd_dir / raw).resolve()
            if is_within(cand, p_res) and cand.is_file():
                found.add(relative_display(cand, p_res))
    return sorted(found)


# ---------------------------------------------------------------------------
# PDF Post-Flight, Font Manifest & Visual Page Sampler
# ---------------------------------------------------------------------------

def inspect_pdf_postflight(
    pdf_path: Path,
    layout_warnings: list[dict[str, Any]],
    font_warnings: list[dict[str, Any]],
    render_pages: bool,
    max_render_pages: int,
    build_dir: Path,
) -> dict[str, Any]:
    info: dict[str, Any] = {
        "header_valid": has_pdf_header(pdf_path),
        "eof_valid": has_pdf_eof(pdf_path),
        "size_bytes": pdf_path.stat().st_size if pdf_path.is_file() else 0,
        "page_count": None,
        "page_size": None,
        "pdf_version": None,
        "fonts": [],
        "unembedded_fonts": [],
        "type3_fonts": [],
        "text_extraction_status": "unavailable",
        "blank_pages": [],
        "unresolved_markers": [],
        "raw_latex_leaks": [],
        "bibliography_heading_visible": False,
        "extracted_text_sha256": None,
        "rendered_previews": [],
    }
    if not pdf_path.is_file() or not info["header_valid"]:
        return info

    # 1. pdfinfo
    pdfinfo_bin = shutil.which("pdfinfo")
    if pdfinfo_bin:
        proc = subprocess.run([pdfinfo_bin, str(pdf_path)], capture_output=True, text=True, errors="replace", timeout=20, check=False)
        if proc.returncode == 0:
            for ln in proc.stdout.splitlines():
                if ln.startswith("Pages:"):
                    try:
                        info["page_count"] = int(ln.split(":", 1)[1].strip())
                    except ValueError:
                        pass
                elif ln.startswith("Page size:"):
                    info["page_size"] = ln.split(":", 1)[1].strip()
                elif ln.startswith("PDF version:"):
                    info["pdf_version"] = ln.split(":", 1)[1].strip()

    # 2. pdffonts
    pdffonts_bin = shutil.which("pdffonts")
    if pdffonts_bin:
        proc = subprocess.run([pdffonts_bin, str(pdf_path)], capture_output=True, text=True, errors="replace", timeout=20, check=False)
        if proc.returncode == 0:
            flines = proc.stdout.splitlines()
            for fl in flines[2:]:
                parts = fl.split()
                if len(parts) >= 5:
                    # Typical columns: name, type (maybe 2 words like Type 1 / CID TrueType), encoding, emb, sub, uni
                    emb_idx = next((idx for idx in range(len(parts) - 1, 0, -1) if parts[idx] in {"yes", "no"} and idx >= 3), None)
                    fname = parts[0]
                    ftype = " ".join(parts[1 : max(2, (emb_idx or 3) - 2)]) if emb_idx else parts[1]
                    emb = parts[emb_idx - 2] if emb_idx and emb_idx >= 2 and parts[emb_idx - 2] in {"yes", "no"} else (parts[emb_idx] if emb_idx else "unknown")
                    font_rec = {"name": fname, "type": ftype, "embedded": emb}
                    info["fonts"].append(font_rec)
                    if emb == "no":
                        info["unembedded_fonts"].append(fname)
                    if "type 3" in ftype.lower():
                        info["type3_fonts"].append(fname)

    # 3. Extract text page-by-page (pdftotext first, then Python fallbacks)
    pages_text: list[str] | None = None
    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        proc = subprocess.run([pdftotext_bin, str(pdf_path), "-"], capture_output=True, text=True, errors="replace", timeout=30, check=False)
        if proc.returncode == 0:
            raw_pages = proc.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            pages_text = raw_pages
            info["text_extraction_status"] = "extracted_pdftotext"
    if pages_text is None:
        # Try optional Python libraries cleanly without requiring them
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
                    pages_text = [page.get_text("text") for page in doc]
                    doc.close()
                    info["text_extraction_status"] = "extracted_pymupdf"
                    break
                else:
                    mod = __import__(mod_name)
                    reader = mod.PdfReader(str(pdf_path))
                    pages_text = [(p.extract_text() or "") for p in reader.pages]
                    info["text_extraction_status"] = f"extracted_{mod_name}"
                    break
            except Exception:
                continue

    if pages_text is not None:
        if info["page_count"] is None:
            info["page_count"] = len(pages_text)
        joined_norm = re.sub(r"\s+", " ", "\n".join(pages_text)).strip()
        info["extracted_text_sha256"] = hashlib.sha256(joined_norm.encode("utf-8", errors="replace")).hexdigest()
        info["bibliography_heading_visible"] = bool(
            re.search(r"(?im)^\s*(?:references|bibliography|works cited|参考文献)\b", "\n".join(pages_text))
        )
        for p_idx, ptxt in enumerate(pages_text, start=1):
            if not ptxt.strip():
                info["blank_pages"].append(p_idx)
                continue
            for m in re.finditer(r"(?:\[\?\]|\?\?)", ptxt):
                lo = max(0, m.start() - 35)
                hi = min(len(ptxt), m.end() + 35)
                snippet = re.sub(r"\s+", " ", ptxt[lo:hi]).strip()
                info["unresolved_markers"].append({"page": p_idx, "marker": m.group(0), "context": snippet})
            for m in RAW_LATEX_LEAK_RE.finditer(ptxt):
                lo = max(0, m.start() - 25)
                hi = min(len(ptxt), m.end() + 35)
                snippet = re.sub(r"\s+", " ", ptxt[lo:hi]).strip()
                info["raw_latex_leaks"].append({"page": p_idx, "token": m.group(0), "context": snippet})
        info["unresolved_markers"] = info["unresolved_markers"][:30]
        info["raw_latex_leaks"] = info["raw_latex_leaks"][:30]

    # 4. Smart Visual Page Sampling (render page 1 + high-risk pages + last page)
    if render_pages and (info["page_count"] or 0) > 0:
        total_p = info["page_count"]
        target_pages: list[int] = [1]
        for lw in layout_warnings:
            if lw.get("tier") in {"severe", "moderate"} and isinstance(lw.get("page"), int):
                if 1 <= lw["page"] <= total_p and lw["page"] not in target_pages:
                    target_pages.append(lw["page"])
        for fw in font_warnings:
            if isinstance(fw.get("page"), int) and 1 <= fw["page"] <= total_p and fw["page"] not in target_pages:
                target_pages.append(fw["page"])
        for um in info["unresolved_markers"]:
            if isinstance(um.get("page"), int) and 1 <= um["page"] <= total_p and um["page"] not in target_pages:
                target_pages.append(um["page"])
        if total_p > 1 and total_p not in target_pages:
            target_pages.append(total_p)
        target_pages = sorted(target_pages[:max_render_pages])

        preview_dir = build_dir / "previews"
        pdftoppm_bin = shutil.which("pdftoppm")
        if pdftoppm_bin:
            preview_dir.mkdir(parents=True, exist_ok=True)
            for pg in target_pages:
                prefix = preview_dir / f"page-{pg:02d}"
                proc = subprocess.run(
                    [pdftoppm_bin, "-png", "-r", "150", "-f", str(pg), "-l", str(pg), "-singlefile", str(pdf_path), str(prefix)],
                    capture_output=True, text=True, timeout=30, check=False,
                )
                out_png = preview_dir / f"page-{pg:02d}.png"
                if proc.returncode == 0 and out_png.is_file():
                    info["rendered_previews"].append({"page": pg, "path": str(out_png)})
        else:
            try:
                import contextlib as _cl
                with _cl.redirect_stdout(sys.stderr):
                    try:
                        import pymupdf  # type: ignore
                    except ImportError:
                        import fitz as pymupdf  # type: ignore
                preview_dir.mkdir(parents=True, exist_ok=True)
                doc = pymupdf.open(str(pdf_path))
                for pg in target_pages:
                    pix = doc[pg - 1].get_pixmap(dpi=150)
                    out_png = preview_dir / f"page-{pg:02d}.png"
                    pix.save(str(out_png))
                    info["rendered_previews"].append({"page": pg, "path": str(out_png)})
                doc.close()
            except Exception:
                pass

    return info


# ---------------------------------------------------------------------------
# Core Build Execution
# ---------------------------------------------------------------------------

def execute_build(
    project: Path,
    main_requested: str | None,
    build_dir: Path,
    engine_requested: str,
    max_passes: int,
    timeout: int,
    total_timeout: int,
    clean: bool,
    deterministic: bool,
    render_pages: bool,
    max_render_pages: int,
) -> tuple[int, dict[str, Any]]:
    t_start = time.monotonic()
    seq = [0]
    project = project.expanduser().resolve()
    build_dir = build_dir.expanduser().resolve()

    report: dict[str, Any] = {
        "schema_version": 2,
        "status": "running",
        "project": str(project),
        "build_dir": str(build_dir),
        "main": None,
        "engine_requested": engine_requested,
        "engine": None,
        "engine_selection_reason": None,
        "clean_build_requested": clean,
        "deterministic_requested": deterministic,
        "auxiliary_state_reused": False,
        "source_auxiliary_state_files": [],
        "commands": [],
        "replay_commands": [],
        "engine_passes": 0,
        "state_history": [],
        "convergence_reason": None,
        "bibliography_backend": None,
        "bibliography_jobs": [],
        "bibliography_status": "not_applicable",
        "bibliography_issues": [],
        "cross_reference_status": "clean",
        "cross_reference_issues": [],
        "layout_review": {"status": "clean", "severe_count": 0, "moderate_count": 0, "minor_count": 0},
        "layout_warnings": [],
        "font_warnings": [],
        "independent_root_causes": [],
        "final_diagnostics": [],
        "outcome_diagnostics": [],
        "final_error_count": 0,
        "outcome_error_count": 0,
        "rerun_required_at_exit": False,
        "environment_manifest": {},
        "pdf": None,
        "pdf_sha256": None,
        "pdf_size_bytes": 0,
        "pdf_state": "absent",
        "pdf_postflight": {},
        "source_tree_sha256": None,
        "source_file_count": 0,
        "failure": None,
    }

    def finalize(code: int, pdf_path: Path | None = None) -> tuple[int, dict[str, Any]]:
        outcome = list(report["final_diagnostics"])
        known = {(d.get("severity"), d.get("category"), d.get("file"), d.get("line"), d.get("message")) for d in outcome}
        for b_item in report["bibliography_issues"]:
            if b_item.get("severity") == "error":
                k = (b_item.get("severity"), b_item.get("category"), b_item.get("file"), b_item.get("line"), b_item.get("message"))
                if k not in known:
                    known.add(k)
                    outcome.append(b_item)
        report["outcome_diagnostics"] = outcome
        report["outcome_error_count"] = sum(1 for d in outcome if d.get("severity") == "error")
        if pdf_path is not None:
            exists = pdf_path.is_file() and pdf_path.stat().st_size > 0
            report["pdf"] = str(pdf_path) if exists else None
            report["pdf_sha256"] = hash_file(pdf_path) if exists else None
            report["pdf_size_bytes"] = pdf_path.stat().st_size if exists else 0
            report["pdf_state"] = (
                "generated_by_successful_build" if exists and report["status"] == "success"
                else "generated_but_unverified_or_failed" if exists
                else "absent"
            )
        report["total_seconds"] = round(time.monotonic() - t_start, 3)
        return code, report

    try:
        if not project.is_dir():
            raise ValueError(f"Project directory does not exist: {project}")
        if build_dir == project or is_within(project, build_dir):
            raise ValueError("--build-dir must not be or contain --project")

        if clean:
            safe_clear_build_dir(build_dir, project)
        else:
            build_dir.mkdir(parents=True, exist_ok=True)
            report["auxiliary_state_reused"] = any(
                p.is_file() and any(p.name.endswith(s) for s in STATE_SUFFIXES)
                for p in build_dir.rglob("*")
            )

        proj_files = collect_project_files(project, [build_dir])
        src_aux = [p for p in proj_files if any(p.name.endswith(s) for s in STATE_SUFFIXES)]
        report["source_auxiliary_state_files"] = [relative_display(p, project) for p in src_aux]
        blocking_src_aux = [p for p in src_aux if not p.name.endswith(".bbl")]
        if src_aux:
            report["auxiliary_state_reused"] = True
        if clean and blocking_src_aux:
            names = ", ".join(relative_display(p, project) for p in blocking_src_aux[:10])
            raise ValueError(
                f"--clean refused stale auxiliary files inside --project (remove them or stage a pristine copy): {names}"
            )

        sources = read_tex_sources(project, [build_dir])
        main_path, _ = locate_root(project, sources, main_requested)
        main_rel = relative_display(main_path, project)
        report["main"] = main_rel
        report["source_tree_sha256"], report["source_file_count"] = hash_tree(project, [build_dir])

        closure, _ = dependency_closure(main_path, project, sources)
        engine, eng_reason = select_engine(main_path, closure, engine_requested)
        aux_info = detect_bib_and_aux_tools(closure)
        bib_backend = aux_info["backend"]

        report["engine"] = engine
        report["engine_selection_reason"] = eng_reason
        report["bibliography_backend"] = bib_backend
        if bib_backend:
            report["bibliography_status"] = "pending"

        # Mirror included .tex subdirectories inside build_dir for nested \include
        for sp in closure:
            if sp.suffix.lower() in {".tex", ".ltx"}:
                rel_parent = sp.parent.resolve().relative_to(project)
                out_parent = (build_dir / rel_parent).resolve()
                if is_within(out_parent, build_dir):
                    out_parent.mkdir(parents=True, exist_ok=True)

        job = main_path.stem
        pdf_path = build_dir / f"{job}.pdf"
        log_path = build_dir / f"{job}.log"
        for stale in (pdf_path, log_path):
            if stale.exists():
                stale.unlink()

        env = make_tex_env(project, deterministic)
        exe = shutil.which(engine)

        if engine == "tectonic":
            engine_argv = [
                exe or engine, "-X", "compile", "--only-cached", "--untrusted",
                "--keep-logs", "--keep-intermediates", "--outdir", str(build_dir), main_rel,
            ]
        else:
            engine_argv = [
                exe or engine,
                "-interaction=nonstopmode",
                "-file-line-error",
                "-no-shell-escape",
                "-recorder",
                f"-output-directory={build_dir}",
                main_rel,
            ]

        if not exe:
            failed_cmd = run_cmd(engine_argv, project, build_dir, min(timeout, 15), env, f"{engine}-unavailable", seq)
            report["commands"].append(failed_cmd)
            report["status"] = "blocked"
            report["failure"] = f"Required TeX engine is not installed or not on PATH: {engine}"
            report["final_diagnostics"] = [{
                "severity": "error", "category": "missing_engine", "file": None, "line": None,
                "message": report["failure"], "next_check": "Report blocker with attempted command; do not fabricate PDF.",
                "is_cascade": False,
            }]
            return finalize(2, pdf_path)

        # Tectonic branch
        if engine == "tectonic":
            if bib_backend not in (None, "bibtex"):
                report["status"] = "blocked"
                report["failure"] = f"Tectonic mode does not replace the required {bib_backend} backend."
                return finalize(2, pdf_path)
            cmd = run_cmd(engine_argv, project, build_dir, timeout, env, "tectonic", seq)
            report["commands"].append(cmd)
            report["replay_commands"].append(" ".join(engine_argv))
            analysis = analyze_tex_log(log_path, project)
            report["final_diagnostics"] = analysis["diagnostics"]
            report["independent_root_causes"] = analysis["independent_root_causes"]
            report["final_error_count"] = analysis["error_count"]
            report["rerun_required_at_exit"] = analysis["rerun_required"]
            report["layout_warnings"] = analysis["layout_warnings"]
            report["font_warnings"] = analysis["font_warnings"]
            report["cross_reference_issues"] = analysis["cross_reference_issues"]
            if cmd["exit_code"] != 0 or analysis["error_count"] > 0 or analysis["rerun_required"]:
                report["status"] = "failed"
                report["failure"] = "Tectonic build failed or did not converge; inspect log and bundle cache."
                return finalize(1, pdf_path)
            if not has_pdf_header(pdf_path):
                report["status"] = "failed"
                report["failure"] = "Tectonic output lacks a valid %PDF- header."
                return finalize(1, pdf_path)
            report["status"] = "success"
            report["convergence_reason"] = "Tectonic completed internal passes cleanly"
            report["pdf_postflight"] = inspect_pdf_postflight(
                pdf_path, analysis["layout_warnings"], analysis["font_warnings"], render_pages, max_render_pages, build_dir
            )
            return finalize(0, pdf_path)

        # Standard TeX Live multi-pass convergence loop
        prev_state_hash: str | None = None
        prev_file_hashes: dict[str, str] = {}
        analysis: dict[str, Any] = {}
        index_ran = False

        for pass_num in range(1, max_passes + 1):
            remaining = total_timeout - (time.monotonic() - t_start)
            if remaining <= 1:
                report["status"] = "failed"
                report["failure"] = f"Build exceeded total wall-clock timeout ({total_timeout}s)."
                return finalize(1, pdf_path)

            cmd_timeout = max(5, min(timeout, int(remaining)))
            cmd = run_cmd(engine_argv, project, build_dir, cmd_timeout, env, f"{engine}-pass-{pass_num}", seq)
            report["commands"].append(cmd)
            report["replay_commands"].append(f"{engine} -interaction=nonstopmode -file-line-error -no-shell-escape {main_rel}")
            report["engine_passes"] = pass_num

            analysis = analyze_tex_log(log_path, project)
            report["final_diagnostics"] = analysis["diagnostics"]
            report["independent_root_causes"] = analysis["independent_root_causes"]
            report["final_error_count"] = analysis["error_count"]
            report["cross_reference_issues"] = analysis["cross_reference_issues"]
            report["layout_warnings"] = analysis["layout_warnings"]
            report["font_warnings"] = analysis["font_warnings"]

            if cmd["exit_code"] != 0 or analysis["error_count"] > 0:
                report["status"] = "failed"
                ind_n = analysis["independent_error_count"]
                report["failure"] = (
                    f"TeX pass {pass_num} failed with {analysis['error_count']} error(s) "
                    f"({ind_n} independent root cause(s)); inspect independent_root_causes."
                )
                return finalize(1, pdf_path)

            # Bibliography pass after Pass 1
            ran_aux_tool = False
            if pass_num == 1 and bib_backend:
                bib_jobs = [job] if bib_backend == "biber" else discover_bibtex_jobs(build_dir, project, job)
                report["bibliography_jobs"] = bib_jobs
                if bib_jobs:
                    bib_exe = shutil.which(bib_backend)
                    if not bib_exe:
                        fail_bib = run_cmd([bib_backend, bib_jobs[0]], build_dir, build_dir, 10, env, f"{bib_backend}-unavailable", seq)
                        report["commands"].append(fail_bib)
                        report["status"] = "blocked"
                        report["bibliography_status"] = "blocked"
                        report["failure"] = f"Required bibliography tool not installed on PATH: {bib_backend}"
                        return finalize(2, pdf_path)
                    for bjob in bib_jobs:
                        if bib_backend == "biber":
                            bib_argv = [bib_exe, "--input-directory", str(project), "--output-directory", str(build_dir), bjob]
                            bib_cwd = project
                        else:
                            bib_argv = [bib_exe, bjob]
                            bib_cwd = build_dir
                        stage_slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", bjob)
                        bcmd = run_cmd(bib_argv, bib_cwd, build_dir, cmd_timeout, env, f"{bib_backend}-{stage_slug}", seq)
                        report["commands"].append(bcmd)
                        report["replay_commands"].append(f"{bib_backend} {bjob}")
                        ran_aux_tool = True
                        blg_items = analyze_blg(build_dir / f"{bjob}.blg")
                        report["bibliography_issues"].extend(blg_items)
                        if bcmd["exit_code"] != 0:
                            report["status"] = "failed"
                            report["bibliography_status"] = "errors_present"
                            report["failure"] = f"Bibliography stage ({bib_backend} {bjob}) exited with {bcmd['exit_code']}."
                            return finalize(1, pdf_path)
                    has_bib_err = any(x["severity"] == "error" for x in report["bibliography_issues"])
                    has_bib_warn = any(x["severity"] == "warning" for x in report["bibliography_issues"])
                    report["bibliography_status"] = "errors_present" if has_bib_err else "warnings_only" if has_bib_warn else "clean"

            # Optional makeindex pass if \makeindex produced a non-empty .idx
            idx_file = build_dir / f"{job}.idx"
            if not index_ran and aux_info["needs_index"] and idx_file.is_file() and idx_file.stat().st_size > 0:
                mi_exe = shutil.which("makeindex")
                if mi_exe:
                    mcmd = run_cmd([mi_exe, idx_file.name], build_dir, build_dir, cmd_timeout, env, "makeindex", seq)
                    report["commands"].append(mcmd)
                    report["replay_commands"].append(f"makeindex {idx_file.name}")
                    index_ran = True
                    ran_aux_tool = True

            cur_hash, cur_count, cur_files = generated_state_hash(build_dir)
            changed_files = [
                f for f in set(cur_files) | set(prev_file_hashes)
                if cur_files.get(f) != prev_file_hashes.get(f)
            ]
            initial_needs_pass = prev_state_hash is None and cur_count > 0
            state_changed = prev_state_hash is not None and cur_hash != prev_state_hash
            report["state_history"].append({
                "engine_pass": pass_num,
                "sha256": cur_hash,
                "file_count": cur_count,
                "log_rerun_required": bool(analysis["rerun_required"]),
                "state_changed": state_changed,
                "changed_files": sorted(changed_files)[:12],
            })

            # Distinguish real unresolved citations (which won't converge if key is missing from .bib)
            need_rerun = bool(analysis["rerun_required"]) or ran_aux_tool or initial_needs_pass or state_changed
            # If pass >= 2, state didn't change, and only remaining rerun trigger is an undefined citation/ref already stable:
            if pass_num >= 2 and not state_changed and not ran_aux_tool and analysis["rerun_required"]:
                # Allow 1 extra pass if pass_num == 2 after bib, else stop early instead of burning max_passes!
                if pass_num >= 3:
                    report["convergence_reason"] = "generated auxiliary state stabilized, but unresolved citations/references remain"
                    prev_state_hash = cur_hash
                    break

            prev_state_hash = cur_hash
            prev_file_hashes = cur_files
            if not need_rerun:
                report["convergence_reason"] = (
                    "final log quiet and auxiliary state converged"
                    if cur_count else "final log quiet with no auxiliary state requiring rerun"
                )
                break
        else:
            report["status"] = "non_converged"
            report["failure"] = f"Auxiliary state did not converge within {max_passes} passes (last changed: {report['state_history'][-1]['changed_files']})."
            return finalize(1, pdf_path)

        # Finalize cross-reference, bibliography, and layout summaries
        undef_cite_in_log = [d for d in analysis["diagnostics"] if d["category"] == "undefined_citation"]
        if undef_cite_in_log:
            report["bibliography_status"] = "errors_present"
        has_undef_ref = any(x["category"] == "undefined_reference" for x in analysis["cross_reference_issues"])
        has_dup_lbl = any(x["category"] == "duplicate_label" for x in analysis["cross_reference_issues"])
        report["cross_reference_status"] = (
            "unresolved" if has_undef_ref else "duplicate_labels" if has_dup_lbl else "clean"
        )

        lw = analysis["layout_warnings"]
        sev_n = sum(1 for x in lw if x["tier"] == "severe")
        mod_n = sum(1 for x in lw if x["tier"] == "moderate")
        min_n = sum(1 for x in lw if x["tier"] == "minor")
        report["layout_review"] = {
            "status": "needs_inspection" if (sev_n or mod_n) else "minor_only" if min_n else "clean",
            "severe_count": sev_n,
            "moderate_count": mod_n,
            "minor_count": min_n,
        }

        report["rerun_required_at_exit"] = bool(analysis.get("rerun_required"))
        if not has_pdf_header(pdf_path):
            report["status"] = "failed"
            report["failure"] = "Compiler exited 0 but output lacks a valid %PDF- header."
            return finalize(1, pdf_path)

        # Build Environment Provenance Lockfile
        postflight = inspect_pdf_postflight(
            pdf_path, lw, analysis["font_warnings"], render_pages, max_render_pages, build_dir
        )
        report["pdf_postflight"] = postflight
        report["environment_manifest"] = {
            "engine": engine,
            "engine_version": analysis.get("engine_version"),
            "bibliography_backend": bib_backend,
            "document_classes": analysis.get("document_classes", []),
            "packages": analysis.get("packages", []),
            "package_count": len(analysis.get("packages", [])),
            "local_inputs_used": extract_local_inputs_from_fls(build_dir / f"{job}.fls", project),
            "pdf_page_count": postflight.get("page_count"),
            "pdf_page_size": postflight.get("page_size"),
            "fonts": postflight.get("fonts", []),
            "deterministic_env": deterministic,
            "replay_commands": report["replay_commands"],
        }

        report["status"] = "success"
        return finalize(0, pdf_path)

    except (ValueError, OSError) as exc:
        report["status"] = "blocked"
        report["failure"] = str(exc)
        return finalize(2, locals().get("pdf_path") if isinstance(locals().get("pdf_path"), Path) else None)
    except Exception as exc:
        report["status"] = "blocked"
        report["failure"] = f"Unexpected build error: {type(exc).__name__}: {exc}"
        return finalize(2, locals().get("pdf_path") if isinstance(locals().get("pdf_path"), Path) else None)


def verify_reproducibility(args: argparse.Namespace, first_report: dict[str, Any]) -> dict[str, Any]:
    """Perform a clean second build into a temporary directory and compare outputs."""
    with tempfile.TemporaryDirectory(prefix="tex-repro-") as tmp:
        repro_dir = Path(tmp) / "build"
        code, second = execute_build(
            project=args.project,
            main_requested=args.main,
            build_dir=repro_dir,
            engine_requested=first_report["engine"] or args.engine,
            max_passes=args.max_passes,
            timeout=args.timeout,
            total_timeout=args.total_timeout,
            clean=True,
            deterministic=args.deterministic,
            render_pages=False,
            max_render_pages=0,
        )
    if code != 0 or second["status"] != "success":
        return {"verified": False, "reason": f"Second clean build did not succeed: {second.get('failure')}"}
    byte_same = (
        first_report.get("pdf_sha256") is not None
        and first_report.get("pdf_sha256") == second.get("pdf_sha256")
    )
    p1 = first_report.get("pdf_postflight", {})
    p2 = second.get("pdf_postflight", {})
    pages_same = p1.get("page_count") is not None and p1.get("page_count") == p2.get("page_count")
    text_same = (
        p1.get("extracted_text_sha256") is not None
        and p1.get("extracted_text_sha256") == p2.get("extracted_text_sha256")
    )
    return {
        "verified": bool(byte_same or (pages_same and text_same)),
        "byte_identical": byte_same,
        "page_count_identical": pages_same,
        "normalized_text_identical": text_same,
        "first_pdf_sha256": first_report.get("pdf_sha256"),
        "second_pdf_sha256": second.get("pdf_sha256"),
        "note": (
            "Bit-for-bit identical PDF across two clean builds." if byte_same
            else "Page count and normalized extracted text match across two clean builds (byte difference likely from PDF timestamps/IDs; pass --deterministic to test SOURCE_DATE_EPOCH=0)."
            if (pages_same and text_same)
            else "PDF text extraction unavailable or differs between clean builds; inspect manually."
        ),
    }


def format_compact_summary(report: dict[str, Any], report_path: Path) -> str:
    lines = ["=== LaTeX Build & Post-Flight Summary ==="]
    lines.append(
        f"Status    : {report['status']} | engine={report['engine']} (passes={report['engine_passes']}) "
        f"| bib={report['bibliography_status']} | xref={report['cross_reference_status']}"
    )
    if report.get("failure"):
        lines.append(f"Failure   : {report['failure']}")
    if report.get("pdf"):
        pf = report.get("pdf_postflight") or {}
        lines.append(
            f"PDF       : {report['pdf']} ({report['pdf_size_bytes']} B, pages={pf.get('page_count')}, "
            f"sha256={str(report.get('pdf_sha256'))[:12]}...)"
        )
        if pf.get("unresolved_markers"):
            lines.append(f"PDF ??    : {len(pf['unresolved_markers'])} marker(s) — first p.{pf['unresolved_markers'][0]['page']}: {pf['unresolved_markers'][0]['context']!r}")
        if pf.get("raw_latex_leaks"):
            lines.append(f"PDF Leaks : {len(pf['raw_latex_leaks'])} raw LaTeX leak(s) — first p.{pf['raw_latex_leaks'][0]['page']}: {pf['raw_latex_leaks'][0]['token']!r}")
        if pf.get("unembedded_fonts"):
            lines.append(f"Fonts     : {len(pf['unembedded_fonts'])} unembedded font(s): {pf['unembedded_fonts'][:5]}")
        if pf.get("rendered_previews"):
            lines.append(f"Previews  : {[p['path'] for p in pf['rendered_previews']]}")

    lr = report.get("layout_review") or {}
    if lr.get("severe_count") or lr.get("moderate_count"):
        lines.append(f"Layout    : {lr['severe_count']} severe (>10pt), {lr['moderate_count']} moderate (3-10pt), {lr['minor_count']} minor overfull box(es)")
        for lw in report.get("layout_warnings", [])[:5]:
            if lw["tier"] in {"severe", "moderate"}:
                lines.append(f"  [L][{lw['tier']}] p.{lw['page']} {lw['file'] or ''}:{lw['lines'] or '?'} — {lw['overflow_pt']}pt overflow")

    if report.get("independent_root_causes"):
        lines.append(f"--- Independent Root Causes ({len(report['independent_root_causes'])}) ---")
        for d in report["independent_root_causes"][:10]:
            loc = f"{d['file']}:{d['line']}" if d.get("file") and d.get("line") else (d.get("file") or "-")
            lines.append(f"  [E][{d['category']}] {loc} — {d['message']}")
            if d.get("source_excerpt"):
                lines.append(f"      src: {d['source_excerpt']}")
            if d.get("context"):
                lines.append(f"      log: {d['context']}")

    bib_errs = [b for b in report.get("bibliography_issues", []) if b["severity"] == "error"]
    if bib_errs:
        lines.append(f"--- Bibliography Errors ({len(bib_errs)}) ---")
        for b in bib_errs[:8]:
            lines.append(f"  [B][{b['category']}] {b['message']}")

    if report.get("reproducibility"):
        rp = report["reproducibility"]
        lines.append(f"Repro     : verified={rp.get('verified')} | byte_identical={rp.get('byte_identical')} | text_identical={rp.get('normalized_text_identical')}")

    mf = report.get("environment_manifest") or {}
    if mf.get("package_count"):
        lines.append(f"Manifest  : {mf['package_count']} packages recorded, {len(mf.get('fonts', []))} fonts recorded")
    lines.append(f"FullJSON  : {report_path}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    project = args.project.expanduser().resolve()
    build_dir = args.build_dir.expanduser().resolve()
    report_path = args.report.expanduser().resolve()

    if report_path.suffix.lower() != ".json" or (is_within(report_path, project) and not is_within(report_path, build_dir)):
        print("ERROR: --report must be a .json file outside --project (or inside --build-dir)", file=sys.stderr)
        return 2

    code, report = execute_build(
        project=project,
        main_requested=args.main,
        build_dir=build_dir,
        engine_requested=args.engine,
        max_passes=args.max_passes,
        timeout=args.timeout,
        total_timeout=args.total_timeout,
        clean=args.clean,
        deterministic=args.deterministic,
        render_pages=args.render_pages,
        max_render_pages=args.max_render_pages,
    )

    if code == 0 and args.verify_repro:
        report["reproducibility"] = verify_reproducibility(args, report)

    write_json_atomic(report_path, report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_compact_summary(report, report_path))
    return code


if __name__ == "__main__":
    sys.exit(main())
