#!/usr/bin/env python3
"""Extract page-aware text and conservative sentence units from a PDF or text file."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "methods", "method", "materials and methods",
    "experimental section", "results", "discussion", "results and discussion", "conclusion",
    "conclusions", "summary", "acknowledgements", "acknowledgments", "keywords",
    "references", "bibliography", "appendix", "supplementary information", "data availability",
    "author contributions", "conflict of interest", "conflicts of interest", "funding",
}
CAPTION_RE = re.compile(r"^(?:fig(?:ure)?s?|table|scheme)\s*\.?\s*(?:[S]?\d+|[IVX]+)\b", re.I)
NUMBERED_HEADING_RE = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{0,150}$")
REFERENCE_START_RE = re.compile(r"^(?:\[\d+\]|\d+\.\s+)\S+")
PAGE_NUMBER_RE = re.compile(r"^(?:\d+|[ivxlcdm]+|page\s+\d+(?:\s+of\s+\d+)?)$", re.I)
TERMINAL_RE = re.compile(r"[.!?][\"'”’)\]]*$")
ABBREVIATIONS = {
    "al", "approx", "ca", "cf", "dr", "e.g", "eq", "eqs", "etc", "fig", "figs",
    "i.e", "mr", "mrs", "ms", "no", "nos", "pp", "prof", "ref", "refs", "sec",
    "st", "vol", "vs",
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Actual PDF, UTF-8 text, or Markdown file")
    parser.add_argument("--out", required=True, help="Output directory for pages.json, units.jsonl, manifest.json")
    parser.add_argument("--first-page", type=int, help="First physical PDF page, 1-based")
    parser.add_argument("--last-page", type=int, help="Last physical PDF page, 1-based")
    parser.add_argument("--layout", action="store_true", help="Use pdftotext -layout for comparison after checking column order")
    parser.add_argument("--id-prefix", help="Optional unit ID prefix, for example SUP")
    parser.add_argument("--min-chars", type=int, default=20, help="Warn below this many non-whitespace characters per page")
    return parser.parse_args()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def compact(text):
    return re.sub(r"\s+", " ", text).strip()


def nonempty_lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def repeated_page_furniture(pages):
    occurrences = defaultdict(set)
    for page in pages:
        lines = nonempty_lines(page["text"])
        positions = set(range(min(3, len(lines)))) | set(range(max(0, len(lines) - 3), len(lines)))
        for index in positions:
            key = compact(lines[index])
            if key and len(key) <= 160:
                occurrences[key].add(page["page"])
    return {key for key, page_numbers in occurrences.items() if len(page_numbers) >= 2}


def looks_structural(line):
    value = line.strip()
    plain = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", value).strip().lower().rstrip(":")
    return bool(
        CAPTION_RE.match(value)
        or NUMBERED_HEADING_RE.match(value)
        or REFERENCE_START_RE.match(value)
        or plain in KNOWN_HEADINGS
    )


def page_blocks(text):
    """Split on blank lines and conservative structural starts without dropping any nonblank line."""
    blocks, current = [], []

    def flush():
        if current:
            blocks.append(list(current))
            current.clear()

    for line in text.splitlines():
        if not line.strip():
            flush()
            continue
        if current and looks_structural(line):
            flush()
        elif current and len(current) == 1 and looks_structural(current[0]) and not CAPTION_RE.match(current[0]):
            flush()
        current.append(line.rstrip())
    flush()
    return blocks


def preliminary_kind(lines, repeated):
    values = [line.strip() for line in lines if line.strip()]
    joined = compact(" ".join(values))
    if joined and all(compact(value) in repeated for value in values):
        return "running_header"
    if PAGE_NUMBER_RE.match(joined):
        return "page_footer"
    if CAPTION_RE.match(joined):
        return "caption"
    plain = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", joined).strip().lower().rstrip(":")
    if plain in KNOWN_HEADINGS or NUMBERED_HEADING_RE.match(joined):
        return "heading"
    raw = "\n".join(lines)
    if "$$" in raw or "\\[" in raw:
        return "formula"
    if "\t" in raw or "|" in raw or len(re.findall(r"\S+\s{3,}\S+", raw)) >= 2:
        return "table"
    if REFERENCE_START_RE.match(joined):
        return "reference"
    return "body"


def normalize_block(lines, kind):
    raw = "\n".join(lines).strip()
    normalization = []
    if kind in {"running_header", "page_footer", "table", "formula"}:
        text = raw
    else:
        dehyphenated, count = re.subn(
            r"([A-Za-z]{2})[-\u00ad]\s*\n\s*([a-z]{2})",
            lambda match: match.group(1) + match.group(2),
            raw,
        )
        if count:
            normalization.append(f"joined_line_end_hyphens:{count}")
        text = compact(dehyphenated)
        if text != raw:
            normalization.append("collapsed_layout_whitespace")
    return text, normalization


def merge_cross_page(blocks):
    """Merge only strong continuations; retain other candidates as warnings for manual review."""
    warnings = []
    by_page = defaultdict(list)
    for index, block in enumerate(blocks):
        by_page[block["pages"][0]].append(index)
    page_numbers = sorted(by_page)
    removed = set()
    for left_page, right_page in zip(page_numbers, page_numbers[1:]):
        if right_page != left_page + 1:
            warnings.append({
                "type": "noncontiguous_pages_not_merged",
                "pages": [left_page, right_page],
                "reason": "an empty or unreadable intervening page requires inspection",
            })
            continue
        # A paragraph merged from an earlier page can still end on this page.
        # Using only the initial page index loses continuations spanning 3+ pages.
        left_indices = [i for i, block in enumerate(blocks) if i not in removed
                        and block["kind"] == "body" and block["pages"][-1] == left_page]
        right_indices = [i for i in by_page[right_page] if i not in removed and blocks[i]["kind"] == "body"]
        if not left_indices or not right_indices:
            continue
        left, right = left_indices[-1], right_indices[0]
        intervening = [
            blocks[i] for i in range(left + 1, right)
            if i not in removed and blocks[i]["kind"] not in {"running_header", "page_footer"}
        ]
        if intervening:
            continue
        left_text, right_text = blocks[left]["source"], blocks[right]["source"]
        terminal = bool(TERMINAL_RE.search(left_text))
        strong = (
            bool(re.search(r"[,;:—–-]$", left_text))
            or (not terminal and bool(re.match(r"^[a-z0-9([{\"']", right_text)))
        )
        if strong:
            blocks[left]["source"] = compact(left_text + " " + right_text)
            blocks[left]["pages"] = sorted(set(blocks[left]["pages"] + blocks[right]["pages"]))
            blocks[left]["normalization"].append("merged_cross_page")
            removed.add(right)
            if re.search(r"[A-Za-z]{2}[-\u00ad]$", left_text) and re.match(r"^[a-z]{2}", right_text):
                warnings.append({"type": "cross_page_hyphen_requires_review", "pages": [left_page, right_page],
                                 "left_source_tail": left_text[-80:], "right_source_head": right_text[:80],
                                 "reason": "Distinguish a split word from a meaningful compound hyphen using the original pages; do not silently delete it."})
        elif not terminal:
            warnings.append({
                "type": "possible_cross_page_continuation",
                "left_source_tail": left_text[-100:],
                "right_source_head": right_text[:100],
                "pages": [left_page, right_page],
            })
    return [block for index, block in enumerate(blocks) if index not in removed], warnings


def split_sentences(text):
    """Conservative boundary detection; concatenation with single spaces must reproduce text."""
    if not text:
        return []
    boundaries = list(re.finditer(r"([.!?][\"'”’)\]]*)\s+", text))
    sentences, start = [], 0
    for match in boundaries:
        token = match.group(1)
        punctuation = token[0]
        prefix = text[:match.start(1) + 1]
        remainder = text[match.end():]
        next_visible = remainder.lstrip("([{\"'“‘")
        if punctuation == ".":
            last_word = re.search(r"([A-Za-z]+(?:\.[A-Za-z]+)*)\.$", prefix)
            if last_word and last_word.group(1).lower() in ABBREVIATIONS:
                continue
            if re.search(r"\b[A-Z]\.$", prefix):
                continue
            if re.search(r"^\s*\d+\.$", prefix):
                continue
        if punctuation == "." and next_visible and next_visible[0].islower():
            continue
        end = match.start(1) + len(token)
        sentence = text[start:end].strip()
        if sentence:
            sentences.append(sentence)
        start = match.end()
    tail = text[start:].strip()
    if tail:
        sentences.append(tail)
    if not sentences:
        sentences = [text]
    if " ".join(sentences) != compact(text):
        raise ValueError("Sentence segmentation failed source-coverage assertion")
    return sentences


def build_units(blocks, id_prefix, source_type):
    prefix = ""
    if id_prefix:
        if not re.fullmatch(r"[A-Za-z0-9]+", id_prefix):
            raise ValueError("--id-prefix must contain only ASCII letters and digits")
        prefix = id_prefix.upper() + "-"
    units = []
    section = "Unknown"
    title_assigned = False
    in_references = False
    paragraph_number = 0
    for block in blocks:
        source = block["source"]
        if not source:
            continue
        kind = block["kind"]
        if kind == "body" and not title_assigned and block["pages"][0] == 1 and len(source) <= 500:
            kind = "title"
            title_assigned = True
        if kind == "heading":
            section = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", compact(source)).rstrip(":") or compact(source)
            in_references = section.strip().lower() in {"references", "bibliography"}
        elif in_references and kind in {"body", "reference"}:
            kind = "reference"
        paragraph_number += 1
        paragraph_id = f"{prefix}P{paragraph_number:04d}"
        pieces = split_sentences(source) if kind in {"body", "caption"} else [source]
        for sentence_index, sentence in enumerate(pieces, 1):
            units.append({
                "unit_id": f"{paragraph_id}-S{sentence_index:02d}",
                "paragraph_id": paragraph_id,
                "sentence_index": sentence_index,
                "pages": block["pages"],
                "source_type": source_type,
                "section": section,
                "kind": kind,
                "source": sentence,
                "normalization": block["normalization"],
                "status": "pending",
                "target": "",
                "term_ids": [],
                "translation_note": "",
                "relation_checked": False,
                "uncertainty": "",
                "exclusion_reason": "",
            })
    return units


def extract_pdf(source, raw_path, args):
    executable = shutil.which("pdftotext")
    if executable:
        command = [executable, "-enc", "UTF-8"]
        if args.layout:
            command.append("-layout")
        if args.first_page is not None:
            command.extend(["-f", str(args.first_page)])
        if args.last_page is not None:
            command.extend(["-l", str(args.last_page)])
        command.extend([str(source), str(raw_path)])
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=120)
        if completed.returncode != 0:
            raise RuntimeError(f"pdftotext failed with exit {completed.returncode}: {completed.stderr.strip()}")
        return raw_path.read_text(encoding="utf-8-sig"), completed.stderr.strip(), "pdftotext"
    try:
        import contextlib
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as _pdf_mod  # type: ignore
            except ImportError:
                import fitz as _pdf_mod  # type: ignore
    except ImportError:
        raise RuntimeError("pdftotext is unavailable and PyMuPDF is not installed; use the runtime PDF/OCR tools and record this extraction failure")
    doc = _pdf_mod.open(str(source))
    try:
        if getattr(doc, "needs_pass", False):
            raise RuntimeError("PDF is encrypted and requires a password")
        total = int(doc.page_count)
        start = max(1, args.first_page or 1)
        end = min(total, args.last_page or total)
        if start > end:
            raise RuntimeError("requested PDF page range exceeds document page count")
        pages = [doc.load_page(i - 1).get_text("text", sort=bool(args.layout)) or "" for i in range(start, end + 1)]
    finally:
        doc.close()
    text = "\f".join(pages) + "\f"
    raw_path.write_text(text, encoding="utf-8")
    return text, "extracted via PyMuPDF fallback (pdftotext unavailable)", "pymupdf"


def main():
    args = parse_args()
    source = Path(args.source).expanduser().resolve()
    out = Path(args.out).expanduser().resolve()
    generated = [out / name for name in ("extracted.txt", "pages.json", "units.jsonl", "manifest.json")]
    if source in generated or any(path.exists() for path in generated):
        print("ERROR: use a fresh output directory; refusing to overwrite source or prior extraction artifacts", file=sys.stderr)
        return 3
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"ERROR: cannot create output directory {out}: {exc}", file=sys.stderr)
        return 3

    def fail(code, message, handoff):
        report = {
            "tool": "prepare_source.py",
            "version": VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "source_name": source.name,
            "checked_path": str(source),
            "status": "failed",
            "exit_code": code,
            "error": message,
            "handoff": handoff,
        }
        try:
            write_json(out / "manifest.json", report)
        except OSError as exc:
            print(f"ERROR: could not persist failure manifest: {exc}", file=sys.stderr)
        print(f"ERROR: {message}", file=sys.stderr)
        return code

    if not source.is_file():
        return fail(3, f"source is not a file: {source}", "Provide the actual source file or correct the input path; do not substitute a same-named paper.")
    if args.first_page is not None and args.first_page < 1 or args.last_page is not None and args.last_page < 1:
        return fail(3, "page numbers must be positive", "Correct the page arguments and rerun in a fresh output directory.")
    if args.first_page and args.last_page and args.first_page > args.last_page:
        return fail(3, "--first-page cannot exceed --last-page", "Correct the page range and rerun in a fresh output directory.")
    if source.suffix.lower() != ".pdf" and (args.first_page or args.last_page or args.layout):
        return fail(3, "PDF page/layout options require a PDF source", "Remove PDF-only options or provide the actual PDF.")
    raw_path = out / "extracted.txt"
    try:
        if source.suffix.lower() == ".pdf":
            text, parser_warning, parser = extract_pdf(source, raw_path, args)
            first_page = args.first_page or 1
            source_type = "pdf"
        else:
            text = source.read_text(encoding="utf-8-sig")
            raw_path.write_text(text, encoding="utf-8")
            parser_warning = ""
            parser = "utf8_text"
            first_page = 1
            source_type = "text"
    except (OSError, UnicodeError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return fail(3, str(exc), "Inspect the actual input, available PDF/OCR tools and permissions; record any subsequent manual extraction.")

    page_texts = text.replace("\r\n", "\n").replace("\r", "\n").split("\f")
    if len(page_texts) > 1 and not page_texts[-1].strip():
        page_texts.pop()
    pages = []
    for offset, page_text in enumerate(page_texts):
        char_count = len(re.sub(r"\s+", "", page_text))
        warning = ""
        if char_count == 0:
            warning = "empty_logical_text_page; inspect source pagination" if source_type == "text" else "no_extracted_text; inspect rendered page or use OCR"
        elif char_count < args.min_chars:
            warning = "low_text_volume; inspect rendered page before assuming empty content"
        pages.append({"page": first_page + offset, "text": page_text, "char_count": char_count, "warning": warning})

    repeated = repeated_page_furniture(pages)
    blocks = []
    for page in pages:
        for lines in page_blocks(page["text"]):
            kind = preliminary_kind(lines, repeated)
            normalized, normalization = normalize_block(lines, kind)
            if normalized:
                blocks.append({"pages": [page["page"]], "kind": kind, "source": normalized, "normalization": normalization})
    blocks, continuation_warnings = merge_cross_page(blocks)
    try:
        units = build_units(blocks, args.id_prefix, source_type)
    except ValueError as exc:
        return fail(4, str(exc), "Inspect the preserved extracted text, correct segmentation explicitly, and rerun in a fresh output directory.")

    kind_counts = Counter(unit["kind"] for unit in units)
    empty_pages = [page["page"] for page in pages if page["char_count"] == 0]
    no_usable_text = not units or all(page["char_count"] == 0 for page in pages)
    empty_plain_text = parser == "utf8_text" and not text.strip()
    if empty_plain_text:
        fatal_error = "source text is empty"
        handoff = "Provide nonempty UTF-8 source text; OCR is not applicable to an empty text file."
    elif no_usable_text:
        fatal_error = "no usable text units"
        handoff = "Inspect rendered PDF pages and use available OCR; mark unreadable pages for manual transcription."
    else:
        fatal_error = ""
        handoff = ""
    manifest = {
        "tool": "prepare_source.py",
        "version": VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source_name": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "source_type": source_type,
        "parser": parser,
        "status": "failed" if no_usable_text else "success",
        "exit_code": 2 if no_usable_text else 0,
        "handoff": handoff,
        "layout_mode": bool(args.layout),
        "first_page": first_page,
        "page_count": len(pages),
        "paragraph_count": len({unit["paragraph_id"] for unit in units}),
        "unit_count": len(units),
        "kind_counts": dict(sorted(kind_counts.items())),
        "empty_pages": empty_pages,
        "parser_warning": parser_warning,
        "warnings": continuation_warnings + ([{"type": "fatal_extraction_error", "message": fatal_error, "handoff": handoff}] if no_usable_text else []),
        "notes": [
            "For PDF input, page numbers are physical PDF pages; for plain text, they are logical pages separated by form feeds.",
            "Raw extracted text is preserved in extracted.txt and pages.json.",
            "Section and kind labels are heuristic candidates; inspect them before fixing scope.",
        ],
    }
    write_json(out / "pages.json", pages)
    write_jsonl(out / "units.jsonl", units)
    write_json(out / "manifest.json", manifest)
    print(json.dumps({"out": str(out), "pages": len(pages), "units": len(units), "empty_pages": empty_pages, "status": manifest["status"]}, ensure_ascii=False))
    if no_usable_text:
        print(f"ERROR: {fatal_error}; {handoff}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
