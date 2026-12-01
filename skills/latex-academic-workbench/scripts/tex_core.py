#!/usr/bin/env python3
"""Shared deterministic TeX, BibTeX, project-closure, and hashing primitives.

Standard library only (Python 3.9+). Preserves line numbers during comment and
verbatim masking so downstream static auditors and build analyzers report exact
file:line locations without false positives from code listings or comments.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Iterator


SKIP_DIRECTORIES = {
    ".git", ".svn", ".hg", "__pycache__", ".idea", ".vscode", ".mypy_cache", ".pytest_cache"
}

STATE_SUFFIXES = (
    ".aux", ".toc", ".lof", ".lot", ".out", ".bbl", ".bcf", ".blg",
    ".glo", ".gls", ".glsdefs", ".idx", ".ind", ".ilg", ".loa", ".lol",
    ".nav", ".snm", ".vrb", ".xdy", ".acn", ".acr", ".alg", ".run.xml",
    ".fls", ".fdb_latexmk", ".synctex.gz", ".synctex", ".nlo", ".nls",
)

VERBATIM_ENVS = frozenset({
    "verbatim", "verbatim*", "lstlisting", "minted", "comment",
    "filecontents", "filecontents*", "Verbatim", "BVerbatim", "LVerbatim",
    "SaveVerbatim", "alltt", "pycode", "pyverbatim", "code",
})

XELATEX_CLASSES = frozenset({
    "ctexart", "ctexrep", "ctexbook", "ctexbeamer",
    "thuthesis", "ustcthesis", "fduthesis", "zjuthesis", "pkuthss",
    "bithesis", "hustthesis", "nwafuthesis", "hithesis", "njuthesis",
    "sjtu", "sjtuthesis", "buptthesis", "ucasthesis",
})

XELATEX_PACKAGES = frozenset({
    "fontspec", "xeCJK", "ctex", "unicode-math", "polyglossia",
    "xunicode", "xltxtra", "zhnumber", "xeCJKfntef",
})

LUALATEX_PACKAGES = frozenset({
    "luacode", "luatexja", "luaotfload", "luamplib", "luapackageloader",
})

# Standard BibTeX required fields (each element may be a tuple meaning any-of)
BIB_REQUIRED_FIELDS: dict[str, list[tuple[str, ...]]] = {
    "article": [("author",), ("title",), ("journal", "journaltitle"), ("year", "date")],
    "inproceedings": [("author",), ("title",), ("booktitle",), ("year", "date")],
    "conference": [("author",), ("title",), ("booktitle",), ("year", "date")],
    "book": [("author", "editor"), ("title",), ("publisher",), ("year", "date")],
    "incollection": [("author",), ("title",), ("booktitle",), ("publisher",), ("year", "date")],
    "inbook": [("author", "editor"), ("title",), ("chapter", "pages"), ("publisher",), ("year", "date")],
    "phdthesis": [("author",), ("title",), ("school", "institution"), ("year", "date")],
    "mastersthesis": [("author",), ("title",), ("school", "institution"), ("year", "date")],
    "techreport": [("author",), ("title",), ("institution",), ("year", "date")],
    "unpublished": [("author",), ("title",), ("note",)],
    "proceedings": [("title",), ("year", "date")],
    "misc": [("title",)],
    "online": [("title",), ("url", "doi")],
}

BIB_TEXT_FIELDS_NO_RAW_SPECIALS = frozenset({
    "title", "booktitle", "journal", "journaltitle", "publisher",
    "author", "editor", "institution", "school", "organization", "series",
})

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


def relative_display(path: Path, start: Path | None = None) -> str:
    """Return POSIX relative path when under start, else resolved string."""
    try:
        if start is not None:
            return path.resolve().relative_to(start.resolve()).as_posix()
    except ValueError:
        pass
    return str(path.resolve())


def is_within(path: Path, parent: Path) -> bool:
    """Return True if resolved path is equal to or nested inside parent."""
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def write_json_atomic(path: Path, value: Any) -> None:
    """Atomically write UTF-8 JSON with deterministic formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=str(path.parent), delete=False, suffix=".tmp"
    ) as handle:
        temp_path = Path(handle.name)
        json.dump(value, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    temp_path.replace(path)


def read_json_strict(path: Path) -> Any:
    """Parse JSON rejecting duplicate keys and non-finite numbers (NaN/Infinity)."""
    def no_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, val in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = val
        return result

    def reject_const(val: str) -> Any:
        raise ValueError(f"Non-finite JSON constant: {val}")

    def parse_finite(val: str) -> float:
        num = float(val)
        if not math.isfinite(num):
            raise ValueError(f"Non-finite JSON number: {val}")
        return num

    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(
            handle,
            object_pairs_hook=no_dups,
            parse_constant=reject_const,
            parse_float=parse_finite,
        )


def hash_file(path: Path) -> str | None:
    """Compute SHA-256 hex digest of a file, or None if absent."""
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_project_files(project: Path, exclude_dirs: list[Path] | None = None) -> list[Path]:
    """List all regular files under project, excluding VCS/cache and excluded dirs."""
    excluded = [d.resolve() for d in (exclude_dirs or [])]
    files: list[Path] = []
    for root, dirs, names in os.walk(project):
        root_path = Path(root)
        kept: list[str] = []
        for name in sorted(dirs):
            if name in SKIP_DIRECTORIES:
                continue
            cand = (root_path / name).resolve()
            if any(is_within(cand, ex) for ex in excluded):
                continue
            kept.append(name)
        dirs[:] = kept
        for name in sorted(names):
            cand = root_path / name
            if any(is_within(cand, ex) for ex in excluded):
                continue
            if cand.is_file():
                files.append(cand)
    return files


def hash_tree(project: Path, exclude_dirs: list[Path] | None = None) -> tuple[str, int]:
    """Compute deterministic SHA-256 over relative paths and contents of project."""
    digest = hashlib.sha256()
    files = collect_project_files(project, exclude_dirs)
    for path in sorted(files, key=lambda p: relative_display(p, project)):
        rel = relative_display(path, project).encode("utf-8", errors="replace")
        file_digest = hash_file(path) or ""
        digest.update(len(rel).to_bytes(8, "big"))
        digest.update(rel)
        digest.update(bytes.fromhex(file_digest))
    return digest.hexdigest(), len(files)


def has_pdf_header(path: Path) -> bool:
    """Return True if path begins with a valid %PDF-X.Y header."""
    if not path.is_file() or path.stat().st_size < 16:
        return False
    with path.open("rb") as handle:
        head = handle.read(32)
    return re.match(rb"%PDF-[0-9]+\.[0-9]+", head) is not None


def has_pdf_eof(path: Path) -> bool:
    """Return True if PDF ends with %%EOF within the trailing 2 KB."""
    if not path.is_file():
        return False
    size = path.stat().st_size
    with path.open("rb") as handle:
        handle.seek(max(0, size - 2048))
        tail = handle.read(2048)
    return b"%%EOF" in tail


def read_tex_sources(project: Path, exclude_dirs: list[Path] | None = None) -> dict[Path, str]:
    """Read all .tex/.ltx/.sty/.cls/.bib/.bst files under project."""
    result: dict[Path, str] = {}
    for path in collect_project_files(project, exclude_dirs):
        if path.suffix.lower() in {".tex", ".ltx", ".sty", ".cls", ".bib", ".bst"}:
            try:
                result[path.resolve()] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return result


def is_escaped(text: str, index: int) -> bool:
    """Return True if character at index is preceded by an odd number of backslashes."""
    bs = 0
    cursor = index - 1
    while cursor >= 0 and text[cursor] == "\\":
        bs += 1
        cursor -= 1
    return (bs % 2) == 1


def strip_tex_comments(text: str) -> str:
    """Strip unescaped % comments while preserving exact line count."""
    out_lines: list[str] = []
    for line in text.splitlines():
        cut = len(line)
        for i, ch in enumerate(line):
            if ch == "%" and not is_escaped(line, i):
                cut = i
                break
        out_lines.append(line[:cut])
    return "\n".join(out_lines)


def _spaces_keep_newlines(s: str) -> str:
    return "".join("\n" if c == "\n" else " " for c in s)


def mask_verbatim_and_comments(text: str) -> str:
    """Replace verbatim environments, \\verb inline spans, and % comments with spaces.

    Preserves exact character indices and line numbers so regex/parser matches map
    1-to-1 to the original file lines.
    """
    n = len(text)
    buf = list(text)
    i = 0
    verb_begin_re = re.compile(r"\\begin\s*\{(" + "|".join(re.escape(e) for e in sorted(VERBATIM_ENVS)) + r")\}")
    inline_verb_re = re.compile(r"\\(?:verb\*?|lstinline)(?![A-Za-z])")

    while i < n:
        ch = text[i]
        # Unescaped comment to end of line
        if ch == "%" and not is_escaped(text, i):
            j = text.find("\n", i)
            if j == -1:
                j = n
            for k in range(i, j):
                buf[k] = " "
            i = j + 1
            continue

        # Verbatim environment or inline verb
        if ch == "\\" and not is_escaped(text, i):
            m_env = verb_begin_re.match(text, i)
            if m_env:
                env_name = m_env.group(1)
                end_pat = re.compile(r"\\end\s*\{" + re.escape(env_name) + r"\}")
                m_end = end_pat.search(text, m_env.end())
                end_pos = m_end.start() if m_end else n
                # Keep \begin{env} and \end{env} intact so env-balance checker sees them;
                # mask only the interior body.
                for k in range(m_env.end(), end_pos):
                    if buf[k] != "\n":
                        buf[k] = " "
                i = m_end.end() if m_end else n
                continue

            m_inline = inline_verb_re.match(text, i)
            if m_inline:
                pos = m_inline.end()
                # Skip optional [...] for \lstinline[opts]|...|
                if m_inline.group(0) == r"\lstinline":
                    while pos < n and text[pos] in " \t":
                        pos += 1
                    if pos < n and text[pos] == "[":
                        close_br = text.find("]", pos + 1)
                        if close_br != -1:
                            pos = close_br + 1
                if pos < n and text[pos] != "\n":
                    delim = text[pos]
                    if delim == "{" and m_inline.group(0) == r"\lstinline":
                        close_pos = text.find("}", pos + 1)
                    else:
                        close_pos = text.find(delim, pos + 1)
                    nl_pos = text.find("\n", pos + 1)
                    if close_pos != -1 and (nl_pos == -1 or close_pos < nl_pos):
                        for k in range(i, close_pos + 1):
                            if buf[k] != "\n":
                                buf[k] = " "
                        i = close_pos + 1
                        continue
        i += 1
    return "".join(buf)


def line_number_at(text: str, pos: int) -> int:
    """1-based line number for character offset pos."""
    return text.count("\n", 0, pos) + 1


def read_balanced(text: str, start: int, open_ch: str, close_ch: str) -> tuple[str, int] | None:
    """Read a balanced delimited group starting at start (where text[start] == open_ch).

    Returns (inner_content, index_after_close) or None if unbalanced.
    """
    n = len(text)
    if start >= n or text[start] != open_ch:
        return None
    depth = 0
    i = start
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
        i += 1
    return None


def skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos] in " \t\r\n":
        pos += 1
    return pos


def iter_command_calls(
    masked_text: str,
    names: set[str] | tuple[str, ...],
    max_opt: int = 1,
    max_req: int = 1,
) -> Iterator[dict[str, Any]]:
    """Yield balanced-brace parsed command calls for any command in names."""
    pat = re.compile(r"\\(" + "|".join(re.escape(nm) for nm in sorted(names, key=len, reverse=True)) + r")(\*?)(?![A-Za-z@])")
    for m in pat.finditer(masked_text):
        if is_escaped(masked_text, m.start()):
            continue
        cmd = m.group(1) + m.group(2)
        pos = m.end()
        opts: list[str] = []
        reqs: list[str] = []
        # Parse interleaved optional [...] and required {...} arguments
        while len(opts) < max_opt or len(reqs) < max_req:
            nxt = skip_ws(masked_text, pos)
            if nxt >= len(masked_text):
                break
            ch = masked_text[nxt]
            if ch == "[" and len(opts) < max_opt and len(reqs) == 0:
                parsed = read_balanced(masked_text, nxt, "[", "]")
                if parsed is None:
                    break
                opts.append(parsed[0])
                pos = parsed[1]
            elif ch == "{" and len(reqs) < max_req:
                parsed = read_balanced(masked_text, nxt, "{", "}")
                if parsed is None:
                    break
                reqs.append(parsed[0])
                pos = parsed[1]
            else:
                break
        yield {
            "command": cmd,
            "base": m.group(1),
            "starred": bool(m.group(2)),
            "line": line_number_at(masked_text, m.start()),
            "start": m.start(),
            "end": pos,
            "opts": opts,
            "args": reqs,
        }


def extract_documentclass(masked_text: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for call in iter_command_calls(masked_text, ("documentclass", "LoadClass", "LoadClassWithOptions"), max_opt=1, max_req=1):
        if call["args"]:
            results.append({
                "command": call["command"],
                "name": call["args"][0].strip(),
                "options": call["opts"][0].strip() if call["opts"] else "",
                "line": call["line"],
            })
    return results


def extract_packages(masked_text: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for call in iter_command_calls(masked_text, ("usepackage", "RequirePackage", "RequirePackageWithOptions"), max_opt=1, max_req=1):
        if not call["args"]:
            continue
        opts = call["opts"][0].strip() if call["opts"] else ""
        for raw_name in call["args"][0].split(","):
            name = raw_name.strip()
            if name:
                results.append({
                    "command": call["command"],
                    "name": name,
                    "options": opts,
                    "line": call["line"],
                })
    return results


def locate_root(
    project: Path,
    sources: dict[Path, str],
    requested: str | None = None,
) -> tuple[Path, list[str]]:
    """Locate the main root .tex file. Returns (root_path, notes)."""
    project_res = project.resolve()
    notes: list[str] = []
    if requested:
        cand = Path(requested)
        if not cand.is_absolute():
            cand = project_res / cand
        cand = cand.resolve()
        if not cand.is_file():
            raise ValueError(f"Root document does not exist: {cand}")
        if not is_within(cand, project_res):
            raise ValueError("Root document must be inside --project")
        return cand, notes

    # Check % !TEX root = ... hints first
    root_hints: dict[Path, int] = {}
    for path, text in sources.items():
        if path.suffix.lower() not in {".tex", ".ltx"}:
            continue
        m = re.search(r"(?im)^\s*%\s*!TEX\s+root\s*=\s*(.+?)\s*$", text)
        if m:
            hinted = (path.parent / m.group(1).strip().strip('"')).resolve()
            if hinted.is_file() and is_within(hinted, project_res):
                root_hints[hinted] = root_hints.get(hinted, 0) + 1

    candidates: list[Path] = []
    subfile_candidates: list[Path] = []
    for path, text in sources.items():
        if path.suffix.lower() not in {".tex", ".ltx"}:
            continue
        masked = mask_verbatim_and_comments(text)
        classes = extract_documentclass(masked)
        if classes and r"\begin{document}" in masked:
            if any(c["name"] == "subfiles" for c in classes):
                subfile_candidates.append(path.resolve())
            else:
                candidates.append(path.resolve())

    if len(candidates) == 1:
        return candidates[0], notes

    if root_hints:
        hinted_roots = [p for p in root_hints if p in candidates]
        if len(hinted_roots) == 1:
            notes.append("Selected root via % !TEX root directive")
            return hinted_roots[0], notes

    if len(candidates) > 1:
        # Prefer conventional names at shallowest directory depth
        conventional_names = {"main.tex", "paper.tex", "manuscript.tex", "thesis.tex", "article.tex", "root.tex"}
        conv = [p for p in candidates if p.name.lower() in conventional_names]
        if len(conv) == 1:
            notes.append(f"Multiple root candidates found; selected conventional root {relative_display(conv[0], project_res)}")
            return conv[0], notes
        # Check top-level directory candidates
        top_level = [p for p in candidates if p.parent.resolve() == project_res]
        if len(top_level) == 1:
            notes.append(f"Multiple root candidates found; selected top-level root {relative_display(top_level[0], project_res)}")
            return top_level[0], notes
        names = ", ".join(relative_display(p, project_res) for p in sorted(candidates))
        raise ValueError(f"Multiple LaTeX root candidates found; specify --main: {names}")

    if len(subfile_candidates) == 1:
        notes.append("Only subfiles root candidate found")
        return subfile_candidates[0], notes

    raise ValueError("No LaTeX root with \\documentclass and \\begin{document} was found; specify --main")


def resolve_local_ref(
    ref: str,
    suffix: str,
    including_file: Path,
    project: Path,
    sources: dict[Path, str],
    prefer_including_dir: bool = False,
) -> Path | None:
    ref = ref.strip().strip('"').strip("'")
    if not ref or "\\" in ref or ref.startswith("#"):
        return None
    ref_path = Path(ref)
    names = [ref] if ref_path.suffix else [ref + suffix, ref]
    bases = (including_file.parent, project) if prefer_including_dir else (project, including_file.parent)
    project_res = project.resolve()
    for base in bases:
        for name in names:
            cand = (base / name).resolve()
            if cand in sources and is_within(cand, project_res):
                return cand
    return None


def dependency_closure(
    main: Path,
    project: Path,
    sources: dict[Path, str],
) -> tuple[dict[Path, str], list[dict[str, Any]]]:
    """Compute reachable local .tex/.cls/.sty/.bib closure from main.

    Returns (selected_sources_map, unresolved_local_includes).
    """
    resolved_sources = {p.resolve(): txt for p, txt in sources.items()}
    main_res = main.resolve()
    pending = [main_res]
    seen: set[Path] = set()
    selected: dict[Path, str] = {}
    unresolved: list[dict[str, Any]] = []

    while pending:
        current = pending.pop(0)
        if current in seen or current not in resolved_sources:
            continue
        seen.add(current)
        raw_text = resolved_sources[current]
        masked = mask_verbatim_and_comments(raw_text)
        classes = extract_documentclass(masked)
        is_subfile = current != main_res and any(c["name"] == "subfiles" for c in classes)
        if is_subfile:
            m_body = re.search(r"\\begin\s*\{document\}", masked)
            active_text = masked[m_body.end():] if m_body else masked
            selected[current] = raw_text[m_body.end():] if m_body else raw_text
        else:
            active_text = masked
            selected[current] = raw_text

        refs: list[tuple[str, str, bool, int, str]] = []
        for cls in classes:
            refs.append((cls["name"], ".cls", False, cls["line"], "class"))
        for pkg in extract_packages(active_text):
            refs.append((pkg["name"], ".sty", False, pkg["line"], "package"))

        # \input, \include, \subfile, \subfileinclude
        for call in iter_command_calls(active_text, ("input", "include", "subfile", "subfileinclude"), max_opt=0, max_req=1):
            if call["args"]:
                refs.append((call["args"][0], ".tex", call["base"].startswith("subfile"), call["line"], call["base"]))
        # Bare TeX \input filename (without braces)
        for m in re.finditer(r"\\input\s+([^\s{%][^%\n\r{}]*)", active_text):
            refs.append((m.group(1).strip(), ".tex", False, line_number_at(active_text, m.start()), "input"))
        # \import{dir}{file} and \subimport{dir}{file}
        for call in iter_command_calls(active_text, ("import", "subimport", "includefrom", "subincludefrom"), max_opt=0, max_req=2):
            if len(call["args"]) == 2:
                joined_ref = call["args"][0].rstrip("/") + "/" + call["args"][1].lstrip("/")
                refs.append((joined_ref, ".tex", call["base"].startswith("sub"), call["line"], call["base"]))
        # \bibliography{a,b} and \addbibresource{a.bib}
        for call in iter_command_calls(active_text, ("bibliography", "nobibliography"), max_opt=0, max_req=1):
            if call["args"]:
                for item in call["args"][0].split(","):
                    if item.strip():
                        refs.append((item.strip(), ".bib", False, call["line"], "bibliography"))
        for call in iter_command_calls(active_text, ("addbibresource",), max_opt=1, max_req=1):
            if call["args"]:
                refs.append((call["args"][0], ".bib", False, call["line"], "addbibresource"))

        for ref_name, suffix, prefer_inc, line_no, kind in refs:
            resolved = resolve_local_ref(
                ref_name, suffix, current, project, resolved_sources,
                prefer_including_dir=prefer_inc or is_subfile,
            )
            if resolved is not None:
                if resolved not in seen:
                    pending.append(resolved)
            elif kind in {"input", "include", "subfile", "subfileinclude", "import", "subimport", "bibliography", "addbibresource"}:
                # Ignore macro-expanded paths like \mybib
                if "\\" not in ref_name and "#" not in ref_name:
                    # Also check if file exists on disk even if non-standard suffix
                    disk_found = False
                    for base in (project.resolve(), current.parent):
                        for cand_name in (ref_name, ref_name + suffix):
                            if (base / cand_name).is_file():
                                disk_found = True
                                break
                    if not disk_found:
                        unresolved.append({
                            "file": relative_display(current, project),
                            "line": line_no,
                            "command": kind,
                            "target": ref_name,
                            "expected_suffix": suffix,
                        })
    return selected, unresolved


def select_engine(
    main: Path,
    closure: dict[Path, str],
    requested: str = "auto",
) -> tuple[str, str]:
    """Select the TeX engine honoring explicit choice, % !TEX directive, classes, packages, and CJK."""
    if requested != "auto":
        return requested, "explicit --engine selection"

    main_text = closure.get(main.resolve(), "")
    directive = re.search(
        r"(?im)^\s*%\s*!TEX\s+(?:TS-)?(?:program|engine)\s*=\s*([A-Za-z0-9_-]+)",
        main_text,
    )
    if directive:
        raw = directive.group(1).lower()
        aliases = {
            "xetex": "xelatex", "xelatex": "xelatex",
            "luatex": "lualatex", "lualatex": "lualatex",
            "pdftex": "pdflatex", "pdflatex": "pdflatex", "latex": "pdflatex",
            "tectonic": "tectonic",
        }
        if raw in aliases:
            return aliases[raw], f"% !TEX program={directive.group(1)} directive in root"
        raise ValueError(f"Unsupported TeX engine directive: {directive.group(1)}")

    masked_all = "\n".join(
        mask_verbatim_and_comments(txt)
        for p, txt in closure.items()
        if p.suffix.lower() in {".tex", ".ltx", ".cls", ".sty"}
    )
    classes = {c["name"] for c in extract_documentclass(masked_all)}
    packages = {p["name"] for p in extract_packages(masked_all)}

    if packages & LUALATEX_PACKAGES or any(p.startswith("luatexja-") for p in packages):
        return "lualatex", "LuaTeX-specific package detected"
    if classes & XELATEX_CLASSES:
        matched = sorted(classes & XELATEX_CLASSES)
        return "xelatex", f"Unicode/CJK document class detected ({', '.join(matched)})"
    if packages & XELATEX_PACKAGES:
        matched = sorted(packages & XELATEX_PACKAGES)
        return "xelatex", f"Unicode/CJK/fontspec package detected ({', '.join(matched)})"

    # Check if TeX body contains CJK characters without legacy CJK/CJKutf8 support
    tex_only = "\n".join(
        mask_verbatim_and_comments(txt)
        for p, txt in closure.items()
        if p.suffix.lower() in {".tex", ".ltx"}
    )
    if CJK_RE.search(tex_only) and not (packages & {"CJK", "CJKutf8"}):
        return "xelatex", "CJK characters detected in source without legacy CJKutf8 package"

    return "pdflatex", "default engine (no Unicode-only class/package or % !TEX directive)"


def detect_bib_and_aux_tools(closure: dict[Path, str]) -> dict[str, Any]:
    """Detect bibliography backend, multi-bib packages, and index/glossary needs."""
    masked_all = "\n".join(
        mask_verbatim_and_comments(txt)
        for p, txt in closure.items()
        if p.suffix.lower() in {".tex", ".ltx", ".cls", ".sty"}
    )
    pkgs = extract_packages(masked_all)
    pkg_names = {p["name"] for p in pkgs}
    biblatex_opts = [p["options"] for p in pkgs if p["name"] == "biblatex"]

    backend: str | None = None
    backend_reason = "no bibliography commands detected"
    if biblatex_opts:
        m = re.search(r"\bbackend\s*=\s*(biber|bibtex8|bibtex)\b", ",".join(biblatex_opts))
        backend = m.group(1) if m else "biber"
        backend_reason = f"biblatex package (backend={backend})"
    elif re.search(r"\\addbibresource\b|\\printbibliography\b", masked_all):
        backend = "biber"
        backend_reason = "biblatex commands (\\addbibresource/\\printbibliography) detected"
    elif re.search(r"\\bibliography\s*\{|\\nobibliography\s*\{", masked_all):
        backend = "bibtex"
        backend_reason = "\\bibliography command detected"

    multi_bib = sorted(pkg_names & {"multibib", "bibunits", "chapterbib"})
    needs_index = bool(re.search(r"\\makeindex\b", masked_all))
    needs_glossary = bool(re.search(r"\\makeglossaries\b|\\makenomenclature\b", masked_all))

    return {
        "backend": backend,
        "backend_reason": backend_reason,
        "multi_bib_packages": multi_bib,
        "needs_index": needs_index,
        "needs_glossary": needs_glossary,
    }


def parse_bib_text(text: str, filename: str = "<bib>") -> dict[str, Any]:
    """Deterministic state-machine BibTeX parser with error and field-quality checks."""
    entries: list[dict[str, Any]] = []
    seen_keys: dict[str, dict[str, Any]] = {}
    duplicates: list[dict[str, Any]] = []
    syntax_errors: list[dict[str, Any]] = []
    missing_fields: list[dict[str, Any]] = []
    unescaped_specials: list[dict[str, Any]] = []
    placeholders: list[dict[str, Any]] = []
    strings: dict[str, str] = {}

    n = len(text)
    i = 0
    while i < n:
        at = text.find("@", i)
        if at == -1:
            break
        # Check if @ is on a comment-like junk prefix or real entry
        m_type = re.match(r"@([A-Za-z][A-Za-z0-9_-]*)\s*([{(])", text[at:])
        if not m_type:
            i = at + 1
            continue
        entry_type = m_type.group(1).lower()
        open_d = m_type.group(2)
        close_d = "}" if open_d == "{" else ")"
        entry_line = line_number_at(text, at)
        body_start = at + m_type.end() - 1
        parsed = read_balanced(text, body_start, open_d, close_d)
        if parsed is None:
            syntax_errors.append({
                "file": filename,
                "line": entry_line,
                "message": f"Unclosed @{entry_type} entry starting with '{open_d}'",
            })
            break
        body, end_pos = parsed
        i = end_pos

        if entry_type in {"comment", "preamble"}:
            continue
        if entry_type == "string":
            m_str = re.match(r"\s*([A-Za-z0-9_:-]+)\s*=\s*(.+)\s*$", body, re.DOTALL)
            if m_str:
                strings[m_str.group(1).lower()] = m_str.group(2).strip().strip('"{}')
            continue

        # Parse citation key before first comma
        comma = body.find(",")
        if comma == -1:
            syntax_errors.append({
                "file": filename,
                "line": entry_line,
                "message": f"@{entry_type} entry missing comma after citation key",
            })
            continue
        key = body[:comma].strip()
        if not key or re.search(r"\s", key):
            syntax_errors.append({
                "file": filename,
                "line": entry_line,
                "message": f"@{entry_type} entry has missing or invalid citation key: {key!r}",
            })
            continue

        key_lower = key.lower()
        if key_lower in seen_keys:
            duplicates.append({
                "file": filename,
                "key": key,
                "line": entry_line,
                "first_line": seen_keys[key_lower]["line"],
                "first_key": seen_keys[key_lower]["key"],
            })

        # Parse fields inside body[comma+1:]
        fields: dict[str, dict[str, Any]] = {}
        f_text = body[comma + 1 :]
        f_offset = body_start + 1 + comma + 1
        pos = 0
        fn = len(f_text)
        while pos < fn:
            # Skip whitespace and stray commas
            while pos < fn and f_text[pos] in " \t\r\n,":
                pos += 1
            if pos >= fn:
                break
            m_name = re.match(r"([A-Za-z][A-Za-z0-9_-]*)\s*=\s*", f_text[pos:])
            if not m_name:
                bad_line = line_number_at(text, f_offset + pos)
                snippet = f_text[pos : pos + 40].strip().splitlines()[0] if f_text[pos:].strip() else ""
                syntax_errors.append({
                    "file": filename,
                    "line": bad_line,
                    "key": key,
                    "message": f"Malformed BibTeX field (possibly missing comma on previous field) near: {snippet!r}",
                })
                break
            fname = m_name.group(1).lower()
            field_line = line_number_at(text, f_offset + pos)
            pos += m_name.end()

            # Read value (possibly concatenated with #)
            val_parts: list[str] = []
            while pos < fn:
                while pos < fn and f_text[pos] in " \t\r\n":
                    pos += 1
                if pos >= fn:
                    break
                c = f_text[pos]
                if c == "{":
                    grp = read_balanced(f_text, pos, "{", "}")
                    if grp is None:
                        syntax_errors.append({
                            "file": filename,
                            "line": field_line,
                            "key": key,
                            "message": f"Unclosed '{{' in field '{fname}'",
                        })
                        pos = fn
                        break
                    val_parts.append(grp[0])
                    pos = grp[1]
                elif c == '"':
                    # Read quote-delimited value allowing nested {...}
                    q_pos = pos + 1
                    depth = 0
                    found_end = False
                    while q_pos < fn:
                        qc = f_text[q_pos]
                        if qc == "\\" and q_pos + 1 < fn:
                            q_pos += 2
                            continue
                        if qc == "{":
                            depth += 1
                        elif qc == "}":
                            depth = max(0, depth - 1)
                        elif qc == '"' and depth == 0:
                            val_parts.append(f_text[pos + 1 : q_pos])
                            pos = q_pos + 1
                            found_end = True
                            break
                        q_pos += 1
                    if not found_end:
                        syntax_errors.append({
                            "file": filename,
                            "line": field_line,
                            "key": key,
                            "message": f"Unclosed quote in field '{fname}'",
                        })
                        pos = fn
                        break
                else:
                    m_bare = re.match(r"([A-Za-z0-9_.:-]+)", f_text[pos:])
                    if not m_bare:
                        break
                    tok = m_bare.group(1)
                    val_parts.append(strings.get(tok.lower(), tok))
                    pos += m_bare.end()

                # Check for # concatenation
                ws_end = pos
                while ws_end < fn and f_text[ws_end] in " \t\r\n":
                    ws_end += 1
                if ws_end < fn and f_text[ws_end] == "#":
                    pos = ws_end + 1
                    continue
                break

            val_str = "".join(val_parts).strip()
            fields[fname] = {"value": val_str, "line": field_line}

            # Check for unescaped & or % in prose fields
            if fname in BIB_TEXT_FIELDS_NO_RAW_SPECIALS:
                for sp in ("&", "%"):
                    for idx_c, ch_c in enumerate(val_str):
                        if ch_c == sp and not is_escaped(val_str, idx_c):
                            unescaped_specials.append({
                                "file": filename,
                                "line": field_line,
                                "key": key,
                                "field": fname,
                                "char": sp,
                                "snippet": val_str[:80],
                            })
                            break

            if re.search(r"\b(?:TODO|TBD|FIXME|XXXX|\?\?\?)\b", val_str):
                placeholders.append({
                    "file": filename,
                    "line": field_line,
                    "key": key,
                    "field": fname,
                    "value": val_str[:80],
                })

            # Advance to next comma or end
            while pos < fn and f_text[pos] in " \t\r\n":
                pos += 1
            if pos < fn and f_text[pos] == ",":
                pos += 1
            elif pos < fn:
                # Missing comma before next field!
                next_line = line_number_at(text, f_offset + pos)
                syntax_errors.append({
                    "file": filename,
                    "line": next_line,
                    "key": key,
                    "message": f"Missing comma after field '{fname}' in @{entry_type}{{{key}}}",
                })

        entry_obj = {
            "type": entry_type,
            "key": key,
            "file": filename,
            "line": entry_line,
            "fields": {k: v["value"] for k, v in fields.items()},
        }
        entries.append(entry_obj)
        seen_keys.setdefault(key_lower, entry_obj)

        # Required field check
        req_groups = BIB_REQUIRED_FIELDS.get(entry_type, [])
        missing = []
        for group in req_groups:
            if not any(fields.get(cand, {}).get("value", "").strip() for cand in group):
                missing.append("/".join(group))
        if missing:
            missing_fields.append({
                "file": filename,
                "line": entry_line,
                "key": key,
                "type": entry_type,
                "missing": missing,
            })

    return {
        "entries": entries,
        "duplicates": duplicates,
        "syntax_errors": syntax_errors,
        "missing_required_fields": missing_fields,
        "unescaped_specials": unescaped_specials,
        "placeholders": placeholders,
    }
