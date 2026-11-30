#!/usr/bin/env python3
"""Compile a LaTeX root and emit auditable, repeatable build evidence.

Standard library only. Manuscript sources are never edited. The selected job's
PDF and log in the build directory are replaced so stale files cannot imply a
successful build. Other generated files are retained between invocations unless
--clean requires a new or empty build directory for the final clean rebuild.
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
import time
from typing import Any, Iterable


FILE_LINE_ERROR = re.compile(
    r"^(?P<file>(?:[A-Za-z]:[\\/][^:]*|[^:\n]+)):(?P<line>\d+):\s*(?P<message>.*)$"
)
CITATION_WARNING = re.compile(
    r"LaTeX Warning: Citation [`'‘](?P<key>.+?)['’] on page .* undefined on input line (?P<line>\d+)"
)
REFERENCE_WARNING = re.compile(
    r"LaTeX Warning: Reference [`'‘](?P<key>.+?)['’] on page .* undefined on input line (?P<line>\d+)"
)
OVERFULL_WARNING = re.compile(r"^(?P<kind>Overfull|Underfull) \\[hv]box (?P<message>.*)$")
RERUN_MARKERS = (
    "Rerun to get",
    "Rerun LaTeX",
    "rerun LaTeX",
    "Please rerun",
    "Label(s) may have changed",
    "There were undefined references",
    "undefined on input line",
)
INCLUDE_PATTERN = re.compile(
    r"\\(input|include|subfile|subfileinclude)\b\s*(?:\{([^{}]+)\}|([^\s%]+))"
)
SKIP_DIRECTORIES = {".git", ".svn", ".hg", "__pycache__", ".idea", ".vscode"}
STATE_SUFFIXES = {
    ".aux", ".toc", ".lof", ".lot", ".out", ".bbl", ".bcf", ".blg",
    ".glo", ".gls", ".glsdefs", ".idx", ".ind", ".loa", ".lol",
    ".nav", ".snm", ".vrb", ".xdy", ".acn", ".acr", ".alg", ".run.xml",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Directory containing the editable LaTeX project")
    parser.add_argument("--main", help="Root .tex file, absolute or relative to --project")
    parser.add_argument("--build-dir", required=True, help="Directory for generated compiler outputs")
    parser.add_argument("--report", required=True, help="Path of the JSON build report")
    parser.add_argument(
        "--engine",
        choices=("auto", "pdflatex", "xelatex", "lualatex", "tectonic"),
        default="auto",
        help="Required engine, or auto to honor directives and preamble evidence",
    )
    parser.add_argument("--max-passes", type=int, default=6, help="Maximum engine passes, including the first")
    parser.add_argument("--timeout", type=int, default=180, help="Timeout in seconds for each external command")
    parser.add_argument("--max-seconds", type=int, default=300, help="Total build budget, including helper tools")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Require a new or empty build directory; refuse to reuse or delete existing outputs",
    )
    args = parser.parse_args()
    if args.max_passes < 1 or args.max_passes > 20:
        parser.error("--max-passes must be between 1 and 20")
    if args.timeout < 1 or args.max_seconds < 1:
        parser.error("--timeout and --max-seconds must be positive")
    return args


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def relative_display(path: Path, start: Path | None = None) -> str:
    try:
        if start is not None:
            return path.resolve().relative_to(start.resolve()).as_posix()
    except ValueError:
        pass
    return str(path.resolve())


def source_files(project: Path, build_dir: Path) -> list[Path]:
    files: list[Path] = []
    build_resolved = build_dir.resolve()
    for root, directories, names in os.walk(project):
        root_path = Path(root)
        kept: list[str] = []
        for name in sorted(directories):
            candidate = root_path / name
            if name in SKIP_DIRECTORIES:
                continue
            try:
                if candidate.resolve().is_relative_to(build_resolved):
                    continue
            except ValueError:
                pass
            kept.append(name)
        directories[:] = kept
        for name in sorted(names):
            candidate = root_path / name
            try:
                if candidate.resolve().is_relative_to(build_resolved):
                    continue
            except ValueError:
                pass
            if candidate.is_file():
                files.append(candidate)
    return files


def read_sources(project: Path, build_dir: Path) -> dict[Path, str]:
    result: dict[Path, str] = {}
    for path in source_files(project, build_dir):
        if path.suffix.lower() in {".tex", ".ltx", ".sty", ".cls", ".bib"}:
            try:
                result[path] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return result


def strip_tex_comments(text: str) -> str:
    """Remove unescaped TeX comments without interpreting macro semantics."""
    cleaned_lines = []
    for line in text.splitlines():
        cut = len(line)
        for index, character in enumerate(line):
            if character != "%":
                continue
            backslashes = 0
            cursor = index - 1
            while cursor >= 0 and line[cursor] == "\\":
                backslashes += 1
                cursor -= 1
            if backslashes % 2 == 0:
                cut = index
                break
        cleaned_lines.append(line[:cut])
    return "\n".join(cleaned_lines)


def locate_root(project: Path, sources: dict[Path, str], requested: str | None) -> Path:
    if requested:
        candidate = Path(requested)
        if not candidate.is_absolute():
            candidate = project / candidate
        candidate = candidate.resolve()
        if not candidate.is_file():
            raise ValueError(f"Root document does not exist: {candidate}")
        if not candidate.is_relative_to(project.resolve()):
            raise ValueError("Root document must be inside --project")
        return candidate

    candidates: list[Path] = []
    for path, text in sources.items():
        if path.suffix.lower() not in {".tex", ".ltx"}:
            continue
        text = strip_tex_comments(text)
        if re.search(r"\\documentclass(?:\s*\[[^]]*\])?\s*\{", text) and r"\begin{document}" in text:
            candidates.append(path)
    full_candidates = [
        path for path in candidates
        if not re.search(
            r"\\documentclass(?:\s*\[[^]]*\])?\s*\{subfiles\}",
            strip_tex_comments(sources[path]),
        )
    ]
    if len(full_candidates) == 1:
        return full_candidates[0].resolve()
    if len(candidates) == 1:
        return candidates[0].resolve()
    conventional = [path for path in full_candidates if path.name.lower() in {"main.tex", "paper.tex", "manuscript.tex"}]
    if len(conventional) == 1:
        return conventional[0].resolve()
    if not candidates:
        raise ValueError("No LaTeX root with \\documentclass and \\begin{document} was found; specify --main")
    names = ", ".join(relative_display(path, project) for path in sorted(candidates))
    raise ValueError(f"Multiple LaTeX root candidates were found; specify --main: {names}")


def resolve_local_reference(
    reference: str,
    suffix: str,
    including_file: Path,
    project: Path,
    sources: dict[Path, str],
    prefer_including_dir: bool = False,
    main_dir: Path | None = None,
) -> Path | None:
    reference = reference.strip().strip('"')
    if not reference or "\\" in reference:
        return None
    reference_path = Path(reference)
    names = [reference] if reference_path.suffix else [reference + suffix]
    bases = (including_file.parent, project, main_dir) if prefer_including_dir else (project, main_dir)
    for base in bases:
        if base is None:
            continue
        for name in names:
            candidate = (base / name).resolve()
            if candidate in sources and candidate.is_relative_to(project.resolve()):
                return candidate
    return None


def dependency_closure(
    main: Path, project: Path, sources: dict[Path, str]
) -> dict[Path, str]:
    """Analyze the selected root and reachable local TeX/class/style files only."""
    resolved_sources = {path.resolve(): text for path, text in sources.items()}
    pending = [main.resolve()]
    seen: set[Path] = set()
    selected: dict[Path, str] = {}
    package_pattern = re.compile(
        r"\\(?:usepackage|RequirePackage)(?:\s*\[[^]]*\])?\s*\{([^{}]+)\}"
    )
    class_pattern = re.compile(r"\\(?:documentclass|LoadClass)(?:\s*\[[^]]*\])?\s*\{([^{}]+)\}")
    subfile_class_pattern = re.compile(r"\\documentclass(?:\s*\[[^]]*\])?\s*\{subfiles\}")

    while pending:
        current = pending.pop(0)
        if current in seen or current not in resolved_sources:
            continue
        seen.add(current)
        text = strip_tex_comments(resolved_sources[current])
        is_included_subfile = current != main.resolve() and bool(subfile_class_pattern.search(text))
        if is_included_subfile:
            body = re.search(r"\\begin\{document\}", text)
            text = text[body.end():] if body else text
            # The subfiles package ignores child preambles in a parent build.
            selected[current] = text
        else:
            selected[current] = resolved_sources[current]
        references: list[tuple[str, str, bool]] = []
        references.extend((match.group(1), ".cls", False) for match in class_pattern.finditer(text))
        for match in package_pattern.finditer(text):
            references.extend((name.strip(), ".sty", False) for name in match.group(1).split(","))
        for match in INCLUDE_PATTERN.finditer(text):
            command = match.group(1)
            references.append((match.group(2) or match.group(3), ".tex", command.startswith("subfile")))
        for reference, suffix, subfile_relative in references:
            resolved = resolve_local_reference(
                reference,
                suffix,
                current,
                project,
                resolved_sources,
                prefer_including_dir=subfile_relative or is_included_subfile,
                main_dir=main.parent,
            )
            if resolved is not None and resolved not in seen:
                pending.append(resolved)
    return selected


PACKAGE_DECLARATION = re.compile(r"\\(?:usepackage|RequirePackage)\s*(?:\[([^]]*)\]\s*)?\{([^{}]+)\}")


def package_declarations(content: str):
    """Yield individual package names with the options of their declaration."""
    for options, group in PACKAGE_DECLARATION.findall(content):
        for name in group.split(","):
            yield name.strip(), options


def select_engine(main: Path, sources: dict[Path, str], requested: str) -> tuple[str, str]:
    if requested != "auto":
        return requested, "explicit command-line selection"
    directive = re.search(r"(?im)^\s*%\s*!TEX\s+(?:program|engine)\s*=\s*([A-Za-z0-9_-]+)", sources.get(main, ""))
    if directive:
        name = directive.group(1).lower()
        aliases = {"xetex": "xelatex", "luatex": "lualatex", "pdftex": "pdflatex", "latex": "pdflatex"}
        if name in aliases or name in {"xelatex", "lualatex", "pdflatex"}:
            return aliases.get(name, name), "TeX engine directive in root document"
        raise ValueError(f"Unsupported TeX engine directive: {directive.group(1)}")
    content = "\n".join(strip_tex_comments(text) for text in sources.values())
    packages = {name for name, _ in package_declarations(content)}
    if packages & {"luatexja", "luacode", "luaotfload"} or any(name.startswith("luatexja-") for name in packages):
        return "lualatex", "LuaTeX-specific package detected"
    if packages & {"fontspec", "xeCJK", "ctex", "unicode-math"}:
        return "xelatex", "Unicode/CJK/fontspec preamble heuristic"
    return "pdflatex", "default for a project without an engine directive or Unicode-only package"


def tree_hash(project: Path, build_dir: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = source_files(project, build_dir)
    for path in sorted(files, key=lambda item: relative_display(item, project)):
        relative = relative_display(path, project).encode("utf-8", errors="replace")
        file_digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                file_digest.update(chunk)
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(file_digest.digest())
    return digest.hexdigest(), len(files)


def file_hash(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generated_state_hash(build_dir: Path) -> tuple[str, int]:
    """Hash generated state that can affect later typesetting passes."""
    paths = [
        path for path in build_dir.rglob("*")
        if path.is_file() and any(path.name.endswith(suffix) for suffix in STATE_SUFFIXES)
    ]
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: relative_display(item, build_dir)):
        relative = relative_display(path, build_dir).encode("utf-8", errors="replace")
        digest.update(relative)
        digest.update(bytes.fromhex(file_hash(path) or hashlib.sha256(b"").hexdigest()))
    return digest.hexdigest(), len(paths)


def set_outcome_diagnostics(report: dict[str, Any]) -> None:
    """Combine last-engine diagnostics with terminal tool/setup errors."""
    outcome = list(report.get("final_diagnostics", []))
    known = {(item.get("severity"), item.get("category"), item.get("file"), item.get("line"), item.get("message"))
             for item in outcome}
    for item in report.get("diagnostics", []):
        if "engine_pass" in item:
            continue
        key = (item.get("severity"), item.get("category"), item.get("file"), item.get("line"), item.get("message"))
        if key not in known:
            known.add(key)
            outcome.append(item)
    report["outcome_diagnostics"] = outcome
    report["outcome_error_count"] = sum(item.get("severity") == "error" for item in outcome)
    report["outcome_warning_count"] = sum(item.get("severity") == "warning" for item in outcome)


def has_pdf_header(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as source:
        return re.match(rb"%PDF-[0-9]+\.[0-9]+(?:\r|\n)", source.read(16)) is not None


def probe_pdf(path: Path, timeout: float = 15) -> int:
    """Read the actual page tree with a PDF parser and return its page count."""
    if not has_pdf_header(path):
        raise ValueError("output lacks a PDF header")
    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo:
        argv = [pdfinfo, str(path)]
        pattern = r"^Pages:\s*(\d+)\s*$"
    else:
        argv = [sys.executable, "-c",
                "import sys; from pypdf import PdfReader; print(len(PdfReader(sys.argv[1], strict=True).pages))",
                str(path)]
        pattern = r"^(\d+)\s*$"
    try:
        response = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  env=dict(os.environ, LC_ALL="C"), timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        raise ValueError("PDF parsing timed out") from error
    if not pdfinfo and "No module named 'pypdf'" in response.stderr:
        raise ValueError("PDF parsing requires pdfinfo or pypdf in this environment")
    match = re.search(pattern, response.stdout, re.MULTILINE)
    if response.returncode or not match or int(match.group(1)) < 1:
        raise ValueError("PDF could not be parsed as a document with at least one page")
    return int(match.group(1))


def capture_pdf(report: dict[str, Any], pdf_path: Path, build_succeeded: bool) -> None:
    exists = pdf_path.is_file() and pdf_path.stat().st_size > 0
    report["pdf"] = str(pdf_path) if exists else None
    report["pdf_sha256"] = file_hash(pdf_path) if exists else None
    report["pdf_size_bytes"] = pdf_path.stat().st_size if exists else 0
    report["pdf_state"] = (
        "generated_by_successful_build" if exists and build_succeeded
        else "generated_but_unverified_or_failed" if exists
        else "absent"
    )


def finish(report: dict[str, Any], report_path: Path, exit_code: int, pdf_path: Path | None = None) -> int:
    set_outcome_diagnostics(report)
    if pdf_path is not None:
        capture_pdf(report, pdf_path, report["status"] == "success")
    write_json(report_path, report)
    return exit_code


def classify(message: str) -> tuple[str, str]:
    """Return a root-cause category and a concrete next inspection step."""
    lower = message.lower()
    if re.search(r"file [`'‘].+?\.sty['’] not found", lower):
        return "missing_package", "Locate the declared package or approved dependency; do not mask its commands with empty macros."
    if re.search(r"file [`'‘].+?\.cls['’] not found", lower):
        return "missing_class", "Restore the required template class and its dependencies, or report that it is unavailable."
    if "font" in lower and any(term in lower for term in ("not found", "cannot be", "cannot find", "not loadable")):
        return "missing_font", "Check the exact font name and engine; record any substitution explicitly."
    if "undefined control sequence" in lower:
        return "undefined_command", "Inspect the preceding package/macro definition and the reported source line before adding dependencies."
    if re.search(r"environment .+ undefined", lower):
        return "undefined_environment", "Check the environment name and the package or class that defines it."
    if "option clash" in lower:
        return "package_conflict", "Inspect package load order and conflicting options; consolidate rather than duplicate loading."
    if "already defined" in lower:
        return "command_redefinition", "Locate both definitions and preserve template commands unless a scoped rename is justified."
    if "extra alignment tab" in lower or "misplaced \\noalign" in lower:
        return "table_alignment", "Check column specification, row terminators, and alignment tokens in the indicated table."
    if any(term in lower for term in ("missing $ inserted", "missing } inserted", "missing { inserted", "extra }", "runaway argument")):
        return "syntax_or_math_delimiter", "Inspect the first unmatched delimiter or math transition; later errors may be cascades."
    if "citation" in lower and "undefined" in lower:
        return "undefined_citation", "Verify bibliography keys and complete the bibliography/engine pass sequence."
    if "reference" in lower and "undefined" in lower:
        return "undefined_reference", "Check matching labels and rerun after earlier structural errors are fixed."
    if "not found" in lower and "file" in lower:
        return "missing_file", "Check the referenced path, extension, case, and inclusion relative to the TeX root."
    if lower.startswith("overfull") or lower.startswith("underfull"):
        return "layout", "Inspect the rendered page and adjust the local structure or widths; do not hide overflow with global scaling."
    return "tex_diagnostic", "Read the surrounding log and source context; fix the earliest independent cause first."


def diagnostic(severity: str, message: str, file: str | None = None, line: int | None = None) -> dict[str, Any]:
    category, hint = classify(message)
    return {
        "severity": severity,
        "category": category,
        "file": file,
        "line": line,
        "message": message.strip(),
        "next_check": hint,
    }


def analyze_log(log_path: Path) -> dict[str, Any]:
    content = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    if not content.strip():
        return {
            "diagnostics": [diagnostic("error", "The engine did not produce a nonempty log for this pass")],
            "diagnostic_count": 1,
            "error_count": 1,
            "warning_count": 0,
            "diagnostics_truncated": 0,
            "rerun_required": False,
            "engine_version": None,
        }
    lines = []
    for raw in content.splitlines():
        if lines and "Warning:" in lines[-1] and not lines[-1].rstrip().endswith("."):
            continuation = re.fullmatch(r"\(([\w-]+)\)\s+(.+)", raw)
            if continuation or (len(lines[-1]) in {79, 255} and raw and not raw.startswith(("!", "\\"))):
                lines[-1] += " " + continuation[2] if continuation else raw
                continue
        lines.append(raw)
    items: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    def add(item: dict[str, Any]) -> None:
        key = (item["severity"], item["category"], item["file"], item["line"], item["message"])
        if key not in seen:
            seen.add(key)
            items.append(item)

    for idx, raw in enumerate(lines):
        line = raw.strip()
        match = FILE_LINE_ERROR.match(line)
        if match:
            message = match.group("message").strip()
            item = diagnostic("error", message, match.group("file"), int(match.group("line")))
            ctx = [lines[j].strip() for j in range(idx + 1, min(idx + 5, len(lines))) if lines[j].strip()]
            if ctx:
                item["context"] = " | ".join(ctx[:3])[:240]
            add(item)
            continue
        if line.startswith("!"):
            item = diagnostic("error", line.lstrip("! "))
            ctx = [lines[j].strip() for j in range(idx + 1, min(idx + 5, len(lines))) if lines[j].strip()]
            if ctx:
                item["context"] = " | ".join(ctx[:3])[:240]
                line_ref = next((re.match(r"l\.(\d+)\b", c) for c in ctx if re.match(r"l\.(\d+)\b", c)), None)
                if line_ref and item.get("line") is None:
                    item["line"] = int(line_ref.group(1))
            add(item)
            continue
        if re.fullmatch(r"No file\s+.+\.(?:ind|gls|acr|nls)\.", line, re.IGNORECASE):
            item = diagnostic("warning", line)
            item["category"] = "missing_generated_index"
            item["next_check"] = "Generate the required index or glossary with the project-specified tool, then rebuild."
            add(item)
            continue
        if re.search(r"\bmultiply[- ]defined\b", line, re.IGNORECASE) and "Warning:" in line:
            item = diagnostic("warning", line)
            item["category"] = "duplicate_label"
            item["next_check"] = "Find the duplicate labels and verify which one each reference should identify."
            add(item)
            continue
        missing_content = re.match(r"No file\s+(.+?\.(?:tex|ltx))\.", line, flags=re.IGNORECASE)
        if missing_content:
            item = diagnostic("error", line)
            item["category"] = "missing_included_source"
            item["next_check"] = "Restore the included TeX source and verify its case-sensitive path before treating the PDF as complete."
            add(item)
            continue
        citation = CITATION_WARNING.search(line)
        if citation:
            add(diagnostic("warning", line, line=int(citation.group("line"))))
            continue
        reference = REFERENCE_WARNING.search(line)
        if reference:
            add(diagnostic("warning", line, line=int(reference.group("line"))))
            continue
        box = OVERFULL_WARNING.match(line)
        if box:
            add(diagnostic("warning", line))
            continue
        if "There were undefined references" in line or "Label(s) may have changed" in line:
            add(diagnostic("warning", line))
            continue
        missing = re.search(r"LaTeX Warning: File [`'‘](?P<name>.+?)['’] not found", line)
        if missing:
            add(diagnostic("warning", line))

    version = lines[0].strip() if lines and lines[0].startswith("This is ") else None
    rerun = any(marker in raw for marker in RERUN_MARKERS for raw in lines)
    error_count = sum(item["severity"] == "error" for item in items)
    warning_count = sum(item["severity"] == "warning" for item in items)
    return {
        "diagnostics": items[:500],
        "diagnostic_count": len(items),
        "error_count": error_count,
        "warning_count": warning_count,
        "diagnostics_truncated": max(0, len(items) - 500),
        "rerun_required": rerun,
        "engine_version": version,
    }


def analyze_blg(blg_path: Path) -> list[dict[str, Any]]:
    """Extract actionable BibTeX/Biber diagnostics from a .blg file if present."""
    if not blg_path.is_file():
        return []
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw in blg_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        severity = None
        lower = line.lower()
        if ("didn't find a database entry" in lower
                or re.search(r"(?:entry|key|database file).*(?:was not found|not found|does not exist|cannot be found)", lower)
                or re.search(r"\bERROR\s+-", line)
                or line.startswith(("I found no ", "Repeated entry", "I couldn't open "))):
            severity = "error"
        elif re.search(r"\bWARN\s+-", line) or line.startswith("Warning--"):
            severity = "warning"
        if severity:
            key = (severity, line)
            if key not in seen:
                seen.add(key)
                item = diagnostic(severity, line, file=blg_path.name)
                if "didn't find a database entry" in line.lower() or "was not found" in line.lower():
                    item["category"] = "undefined_citation"
                    item["next_check"] = "Check the missing citation key against the .bib file without inventing metadata."
                elif "repeated entry" in line.lower():
                    item["category"] = "duplicate_bib_entry"
                    item["next_check"] = "Deduplicate or reconcile the repeated BibTeX key in the .bib file."
                else:
                    item["category"] = "bibliography_tool"
                items.append(item)
    return items


def merge_diagnostics(report: dict[str, Any], items: Iterable[dict[str, Any]]) -> None:
    known = {(item.get("severity"), item.get("category"), item.get("file"), item.get("line"), item.get("message"))
             for item in report["diagnostics"]}
    for item in items:
        key = (item.get("severity"), item.get("category"), item.get("file"), item.get("line"), item.get("message"))
        if key not in known:
            known.add(key)
            report["diagnostics"].append(item)


def run_command(
    argv: list[str], cwd: Path, output_dir: Path, timeout: float, environment: dict[str, str], stage: str
) -> dict[str, Any]:
    sequence = run_command.sequence
    run_command.sequence += 1
    output_path = output_dir / f"command-{sequence:02d}-{stage}.log"
    record: dict[str, Any] = {
        "stage": stage,
        "argv": argv,
        "cwd": str(cwd),
        "output_log": str(output_path),
        "exit_code": None,
        "seconds": None,
    }
    started = time.monotonic()
    try:
        with output_path.open("wb") as handle:
            completed = subprocess.run(
                argv,
                cwd=str(cwd),
                env=environment,
                stdout=handle,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
            )
        record["exit_code"] = completed.returncode
    except subprocess.TimeoutExpired:
        record["exit_code"] = 124
        record["failure"] = f"Command exceeded {timeout} seconds"
    except OSError as error:
        record["exit_code"] = 127
        record["failure"] = f"{type(error).__name__}: {error}"
    record["seconds"] = round(time.monotonic() - started, 3)
    return record


run_command.sequence = 1


def bibliography_backend(sources: dict[Path, str]) -> str | None:
    content = "\n".join(strip_tex_comments(text) for text in sources.values())
    options = [setting for name, setting in package_declarations(content) if name == "biblatex"]
    if options:
        backend = re.search(r"\bbackend\s*=\s*(biber|bibtex8|bibtex)\b", ",".join(options))
        return backend.group(1) if backend else "biber"
    if re.search(r"\\bibliography\s*\{", content):
        return "bibtex"
    return None


def discover_bibtex_jobs(build_dir: Path, project: Path, job: str) -> list[str]:
    """Find BibTeX jobs only in AUX files recorded by the current engine pass."""
    main_aux = build_dir / f"{job}.aux"
    recorder = build_dir / f"{job}.fls"
    aux_paths: set[Path] = set()
    if recorder.is_file():
        cwd = project
        for line in recorder.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("PWD "):
                cwd = Path(line[4:])
                if not cwd.is_absolute():
                    cwd = project / cwd
            if not line.startswith("OUTPUT ") or not line.endswith(".aux"):
                continue
            raw_path = Path(line[7:])
            for base in (cwd, project, build_dir):
                candidate = (base / raw_path).resolve()
                if candidate.is_relative_to(build_dir.resolve()) and candidate.is_file():
                    aux_paths.add(candidate)
                    break
    elif main_aux.is_file():
        aux_paths.add(main_aux.resolve())
    elif not main_aux.exists():
        # Some lightweight TeX-compatible tools emit no AUX/recorder; retain a
        # conventional attempt so their own diagnostics decide backend success.
        return [job]

    texts: dict[Path, str] = {}
    for path in sorted(aux_paths):
        try:
            texts[path] = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    selected = [path for path, text in texts.items() if "\\bibdata" in text]
    jobs: list[str] = []
    for path in sorted(selected):
        relative = path.relative_to(build_dir.resolve())
        jobs.append(str(relative.with_suffix("")).replace("\\", "/"))
    return jobs


def path_with_default(variable: str, directories: tuple[Path, ...], environment: dict[str, str]) -> None:
    old = environment.get(variable, "")
    environment[variable] = os.pathsep.join([*(str(path) for path in dict.fromkeys(directories)), old])


def run_tectonic(report, argv, project, build_dir, invoke, environment, backend):
    """Use Tectonic's own reruns, then inspect its last log and PDF."""
    report["engine_passes"] = None
    report["bibliography_backend"] = backend
    report["state_tracking"] = "tectonic_managed"
    if backend not in (None, "bibtex"):
        report["status"] = "blocked"
        report["failure"] = f"Tectonic mode does not replace the required {backend} backend"
        return 2
    version = invoke([argv[0], "--version"], project, environment, "tectonic-version", limit=10, optional=True)
    version_log = Path(version["output_log"])
    if version["exit_code"] == 0 and version_log.is_file():
        version_lines = version_log.read_text(encoding="utf-8", errors="replace").splitlines()
        if version_lines:
            report["engine_version"] = version_lines[0].strip()
    command = invoke(argv, project, environment, "tectonic")
    log_path = build_dir / (Path(report["main"]).stem + ".log")
    pdf_path = log_path.with_suffix(".pdf")
    analysis = analyze_log(log_path)
    report["final_diagnostics"] = analysis["diagnostics"]
    report["final_error_count"] = analysis["error_count"]
    report["final_warning_count"] = analysis["warning_count"]
    report["rerun_required_at_exit"] = analysis["rerun_required"]
    if backend == "bibtex":
        for candidate in build_dir.rglob("*.blg"):
            aux = candidate.with_suffix(".aux")
            if candidate == pdf_path.with_suffix(".blg") or (
                    aux.is_file() and "\\bibdata" in aux.read_text(encoding="utf-8", errors="replace")):
                merge_diagnostics(report, analyze_blg(candidate))
    if command["exit_code"] or analysis["error_count"] or analysis["rerun_required"]:
        report["status"] = "failed"
        report["failure"] = "Tectonic did not complete a quiet build. Check the command log and local bundle cache."
        return 1
    report["status"] = "success"
    report["convergence_reason"] = "Tectonic completed its internal passes and the final log requested no rerun"
    return 0


def main() -> int:
    args = parse_args()
    deadline = time.monotonic() + args.max_seconds
    project = Path(args.project).expanduser().resolve()
    build_dir = Path(args.build_dir).expanduser().resolve()
    report_path = Path(args.report).expanduser().resolve()
    if build_dir == project or build_dir in project.parents:
        print("ERROR: build directory must not be the project directory or contain it", file=sys.stderr)
        return 2
    if report_path.suffix.lower() != ".json" or (report_path.is_relative_to(project) and not report_path.is_relative_to(build_dir)):
        print("ERROR: report must be a .json file outside the source tree (or inside the separate build directory)", file=sys.stderr)
        return 2
    report: dict[str, Any] = {
        "schema_version": 1,
        "status": "running",
        "project": str(project),
        "build_dir": str(build_dir),
        "main": None,
        "engine_requested": args.engine,
        "engine": None,
        "engine_selection_reason": None,
        "engine_version": None,
        "commands": [],
        "engine_passes": 0,
        "max_seconds": args.max_seconds,
        "clean_build_requested": args.clean,
        "auxiliary_state_reused": None,
        "analyzed_sources": [],
        "source_auxiliary_state_files": [],
        "created_output_directories": [],
        "state_history": [],
        "convergence_reason": None,
        "bibliography_backend": None,
        "bibliography_jobs": [],
        "diagnostics": [],
        "final_diagnostics": [],
        "final_diagnostic_scope": "last TeX engine log; use outcome_diagnostics for terminal tool/setup errors",
        "final_error_count": 0,
        "final_warning_count": 0,
        "pdf": None,
        "pdf_sha256": None,
        "pdf_size_bytes": 0,
        "pdf_pages": None,
        "pdf_state": "not_checked",
        "source_tree_sha256": None,
        "source_file_count": None,
        "artifacts_replaced": [],
    }

    def remaining() -> float:
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError("Total build budget exhausted")
        return seconds

    def invoke(argv, cwd, environment, stage, *, limit=None, optional=False):
        timeout = min(args.timeout, limit or args.timeout, remaining())
        record = run_command(argv, cwd, build_dir, timeout, environment, stage)
        report["commands"].append(record)
        if record["exit_code"] == 124 and not optional:
            raise TimeoutError(f"{stage} exceeded its time budget; see {record['output_log']}")
        return record

    def finish_success(pdf_path: Path) -> int:
        report["compiler_success"] = True
        try:
            report["pdf_pages"] = probe_pdf(pdf_path, min(15, remaining()))
        except ValueError as error:
            report["failure"] = str(error)
        set_outcome_diagnostics(report)
        blockers = {"duplicate_label", "missing_generated_index", "missing_file", "undefined_citation"}
        if report["outcome_error_count"] or any(item["category"] in blockers for item in report["outcome_diagnostics"]):
            report["failure"] = "Final log or bibliography reports unresolved issues; see outcome_diagnostics"
        if report.get("failure"):
            report["status"] = "failed"
        return finish(report, report_path, 0 if report["status"] == "success" else 1, pdf_path)

    try:
        if not project.is_dir():
            raise ValueError(f"Project directory does not exist: {project}")
        if build_dir == project or build_dir in project.parents:
            raise ValueError("--build-dir must not be the project directory or contain it")
        if build_dir.exists() and not build_dir.is_dir():
            raise ValueError("--build-dir exists but is not a directory")
        preexisting_entries = list(build_dir.iterdir()) if build_dir.exists() else []
        if args.clean and preexisting_entries:
            raise ValueError(
                "--clean requires a new or empty build directory; choose another path rather than reusing or deleting outputs"
            )
        build_dir.mkdir(parents=True, exist_ok=True)
        report["auxiliary_state_reused"] = any(
            path.is_file() and any(path.name.endswith(suffix) for suffix in STATE_SUFFIXES)
            for path in build_dir.rglob("*")
        )
        project_source_files = source_files(project, build_dir)
        source_auxiliary_files = [
            path for path in project_source_files
            if any(path.name.endswith(suffix) for suffix in STATE_SUFFIXES)
        ]
        report["source_auxiliary_state_files"] = [
            relative_display(path, project) for path in source_auxiliary_files
        ]
        report["auxiliary_state_reused"] = report["auxiliary_state_reused"] or bool(source_auxiliary_files)
        blocking_source_state = [path for path in source_auxiliary_files if not path.name.endswith(".bbl")]
        if args.clean and blocking_source_state:
            names = ", ".join(relative_display(path, project) for path in blocking_source_state[:12])
            raise ValueError(
                "--clean refuses generated auxiliary state inside the source tree; restore pristine sources or stage a clean copy: " + names
            )
        sources = read_sources(project, build_dir)
        main_path = locate_root(project, sources, args.main)
        report["main"] = relative_display(main_path, project)
        report["source_tree_sha256"], report["source_file_count"] = tree_hash(project, build_dir)
        selected_sources = dependency_closure(main_path, project, sources)
        report["analyzed_sources"] = sorted(relative_display(path, project) for path in selected_sources)
        for content in selected_sources.values():
            for match in INCLUDE_PATTERN.finditer(strip_tex_comments(content)):
                if match[1] not in {"include", "subfileinclude"}:
                    continue
                include = Path((match[2] or match[3]).strip())
                if include.is_absolute() or not (build_dir / include).resolve().is_relative_to(build_dir):
                    raise ValueError("An include would create an AUX path outside --build-dir")
                output_parent = (build_dir / include.parent).resolve()
                if not output_parent.exists():
                    output_parent.mkdir(parents=True, exist_ok=True)
                    report["created_output_directories"].append(str(output_parent))
        engine, reason = select_engine(main_path, selected_sources, args.engine)
        report["engine"] = engine
        report["engine_selection_reason"] = reason

        job = main_path.stem
        pdf_path = build_dir / f"{job}.pdf"
        log_path = build_dir / f"{job}.log"
        for generated in (pdf_path, log_path, build_dir / f"{job}.fls"):
            if generated.exists():
                generated.unlink()
                report["artifacts_replaced"].append(str(generated))
        executable = shutil.which(engine)
        environment = os.environ.copy()
        for variable in ("BIBINPUTS", "BSTINPUTS", "TEXINPUTS"):
            path_with_default(variable, (project, main_path.parent), environment)
        environment["max_print_line"] = "255"
        engine_argv = [
            executable or engine,
            "-interaction=nonstopmode",
            "-file-line-error",
            "-no-shell-escape",
            "-recorder",
            f"-output-directory={build_dir}",
            relative_display(main_path, project),
        ]
        if engine == "tectonic":
            engine_argv = [executable or engine, "-X", "compile", "--only-cached", "--untrusted",
                           "--keep-logs", "--keep-intermediates", "--outdir", str(build_dir),
                           relative_display(main_path, project)]
        if not executable:
            invoke(engine_argv, project, environment, f"{engine}-unavailable")
            report["status"] = "blocked"
            report["diagnostics"].append(diagnostic("error", f"Required TeX engine is not installed or not on PATH: {engine}"))
            report["failure"] = f"Required engine unavailable: {engine}; attempted command is recorded"
            return finish(report, report_path, 2, pdf_path)

        if engine == "tectonic":
            status = run_tectonic(report, engine_argv, project, build_dir, invoke, environment,
                                  bibliography_backend(selected_sources))
            if status == 0:
                return finish_success(pdf_path)
            return finish(report, report_path, status, pdf_path)

        analysis: dict[str, Any] = {}
        previous_state_hash: str | None = None
        for pass_number in range(1, args.max_passes + 1):
            pdf_path.unlink(missing_ok=True)
            log_path.unlink(missing_ok=True)
            command = invoke(engine_argv, project, environment, f"{engine}-pass-{pass_number}")
            report["engine_passes"] = pass_number
            analysis = analyze_log(log_path)
            report["engine_version"] = analysis.get("engine_version") or report["engine_version"]
            report["final_diagnostics"] = analysis["diagnostics"]
            report["final_error_count"] = analysis["error_count"]
            report["final_warning_count"] = analysis["warning_count"]
            report["final_diagnostics_truncated"] = analysis["diagnostics_truncated"]
            pass_diagnostics = [dict(item, engine_pass=pass_number) for item in analysis["diagnostics"]]
            merge_diagnostics(report, pass_diagnostics)
            if command["exit_code"] != 0 or analysis["error_count"] > 0:
                report["status"] = "failed"
                report["failure"] = f"TeX engine pass {pass_number} failed; inspect the earliest independent error"
                return finish(report, report_path, 1, pdf_path)

            backend = bibliography_backend(selected_sources) if pass_number == 1 else report["bibliography_backend"]
            report["bibliography_backend"] = backend
            if pass_number == 1 and backend:
                bibliography_jobs = [job] if backend == "biber" else discover_bibtex_jobs(build_dir, project, job)
                report["bibliography_jobs"] = bibliography_jobs
                if bibliography_jobs:
                    bibliography_executable = shutil.which(backend)
                    if not bibliography_executable:
                        invoke(
                            [backend, bibliography_jobs[0]],
                            build_dir,
                            environment,
                            f"{backend}-unavailable",
                        )
                        report["status"] = "blocked"
                        report["diagnostics"].append(diagnostic("error", f"Required bibliography tool is not installed or not on PATH: {backend}"))
                        report["failure"] = f"Required bibliography tool unavailable: {backend}; attempted command is recorded"
                        return finish(report, report_path, 2, pdf_path)
                    for bibliography_job in bibliography_jobs:
                        stage_suffix = re.sub(r"[^A-Za-z0-9_.-]+", "-", bibliography_job)
                        blg = build_dir / f"{bibliography_job}.blg"
                        bbl = blg.with_suffix(".bbl")
                        blg.unlink(missing_ok=True)
                        bbl.unlink(missing_ok=True)
                        bibliography_command = invoke(
                            [bibliography_executable, bibliography_job],
                            build_dir,
                            environment,
                            f"{backend}-{stage_suffix}",
                        )
                        bibliography_diagnostics = analyze_blg(blg)
                        merge_diagnostics(report, bibliography_diagnostics)
                        if (bibliography_command["exit_code"] != 0 or not blg.is_file() or blg.stat().st_size == 0
                                or not bbl.is_file()
                                or bbl.stat().st_size == 0
                                or any(item["severity"] == "error" for item in bibliography_diagnostics)):
                            report["status"] = "failed"
                            report["failure"] = f"Bibliography stage failed: {backend}; see {bibliography_command['output_log']}"
                            bibliography_item = diagnostic(
                                "error",
                                f"Bibliography tool {backend} for {bibliography_job}: exit {bibliography_command['exit_code']}; inspect BLG and fresh BBL",
                            )
                            bibliography_item["category"] = "bibliography_tool"
                            bibliography_item["evidence"] = bibliography_command["output_log"]
                            merge_diagnostics(report, [bibliography_item])
                            return finish(report, report_path, 1, pdf_path)

            current_state_hash, state_file_count = generated_state_hash(build_dir)
            initial_state_requires_pass = previous_state_hash is None and state_file_count > 0
            state_changed = previous_state_hash is not None and current_state_hash != previous_state_hash
            report["state_history"].append({
                "engine_pass": pass_number,
                "sha256": current_state_hash,
                "file_count": state_file_count,
                "log_rerun_required": bool(analysis["rerun_required"]),
                "initial_state_requires_pass": initial_state_requires_pass,
                "state_changed": state_changed,
            })
            rerun = (
                bool(analysis["rerun_required"])
                or (pass_number == 1 and bool(report["bibliography_jobs"]))
                or initial_state_requires_pass
                or state_changed
            )
            previous_state_hash = current_state_hash
            if not rerun:
                report["convergence_reason"] = (
                    "final log quiet and generated state stable"
                    if state_file_count
                    else "final log quiet and no generated state required another pass"
                )
                break
        else:
            report["status"] = "failed"
            report["failure"] = f"Build did not converge within {args.max_passes} engine passes"
            return finish(report, report_path, 1, pdf_path)

        report["rerun_required_at_exit"] = bool(analysis.get("rerun_required"))
        if report["rerun_required_at_exit"]:
            report["status"] = "failed"
            report["failure"] = f"References or layout still require another pass after {args.max_passes} engine passes"
        else:
            report["status"] = "success"
            return finish_success(pdf_path)
        return finish(report, report_path, 0 if report["status"] == "success" else 1, pdf_path)

    except TimeoutError as error:
        report["status"] = "timed_out"
        report["failure"] = str(error)
        report["diagnostics"].append(diagnostic("error", str(error)))
        return finish(report, report_path, 124, locals().get("pdf_path"))
    except (ValueError, OSError) as error:
        report["status"] = "blocked"
        report["failure"] = str(error)
        report["diagnostics"].append(diagnostic("error", str(error)))
        pdf_candidate = locals().get("pdf_path")
        return finish(report, report_path, 2, pdf_candidate if isinstance(pdf_candidate, Path) else None)
    except Exception as error:  # Preserve an honest report for unexpected tool/runtime faults.
        report["status"] = "blocked"
        report["failure"] = f"Unexpected build runner error: {type(error).__name__}: {error}"
        pdf_candidate = locals().get("pdf_path")
        return finish(report, report_path, 2, pdf_candidate if isinstance(pdf_candidate, Path) else None)


if __name__ == "__main__":
    sys.exit(main())
