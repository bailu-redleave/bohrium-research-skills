#!/usr/bin/env python3
"""Universal stdlib text extraction and encoding health inspection.

Supports UTF-8 plain text, Markdown, LaTeX, multi-file manuscripts, and pure-stdlib
DOCX extraction (via zipfile + xml.etree.ElementTree) with strict encoding checks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
sys.dont_write_bytecode = True
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any


MOJIBAKE_PATTERNS = [
    re.compile(r"Ã[\x80-\xbf]"),
    re.compile(r"â€[\x98-\x9f\xa0-\xa6]"),
    re.compile(r"ï»¿"),
    re.compile(r"(?:锘|锛|銆|鈥|鈥|鈥|鍙|鏈|涓){2,}"),
]

WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def inspect_text_health(text: str, raw_bytes: bytes | None = None, path: Path | None = None) -> dict[str, Any]:
    """Check encoding health, line endings, control characters, and mojibake suspects."""
    has_bom = bool(raw_bytes and raw_bytes.startswith(b"\xef\xbb\xbf"))
    crlf_count = raw_bytes.count(b"\r\n") if raw_bytes is not None else 0
    lf_only = (raw_bytes.count(b"\n") - crlf_count) if raw_bytes is not None else text.count("\n")
    if crlf_count and lf_only:
        line_endings = "mixed"
    elif crlf_count:
        line_endings = "crlf"
    else:
        line_endings = "lf"

    replacement_count = text.count("\ufffd")
    control_chars = [
        {"char": repr(ch), "offset": idx}
        for idx, ch in enumerate(text)
        if ord(ch) < 32 and ch not in ("\n", "\r", "\t")
    ]
    mojibake_hits = []
    for pat in MOJIBAKE_PATTERNS:
        for match in pat.finditer(text):
            mojibake_hits.append({"snippet": match.group(0), "offset": match.start()})
            if len(mojibake_hits) >= 20:
                break

    issues = []
    if replacement_count:
        issues.append(f"contains {replacement_count} Unicode replacement character(s) (U+FFFD)")
    if control_chars:
        issues.append(f"contains {len(control_chars)} unexpected ASCII control character(s)")
    if mojibake_hits:
        issues.append(f"detected {len(mojibake_hits)} potential mojibake sequence(s)")

    return {
        "path": str(path) if path else None,
        "utf8_valid": True,
        "has_bom": has_bom,
        "line_endings": line_endings,
        "replacement_char_count": replacement_count,
        "control_char_count": len(control_chars),
        "control_char_samples": control_chars[:10],
        "mojibake_suspect_count": len(mojibake_hits),
        "mojibake_samples": mojibake_hits[:10],
        "healthy": not issues,
        "issues": issues,
        "original_bytes_sha256": hashlib.sha256(raw_bytes).hexdigest() if raw_bytes is not None else None,
        "normalized_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def read_text_strict(path: Path) -> tuple[str, dict[str, Any]]:
    """Strictly decode a UTF-8 (or UTF-8-SIG) file; never silently drop bad bytes."""
    raw = path.read_bytes()
    if b"\x00" in raw:
        pos = raw.index(b"\x00")
        raise ValueError(f"{path}: NUL byte found at byte offset {pos}; refuses silent decoding")
    try:
        decoded = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        snippet = raw[max(0, exc.start - 8): min(len(raw), exc.end + 8)].hex()
        raise ValueError(
            f"{path}: strict UTF-8 decode failed at byte {exc.start} ({exc.reason}; hex={snippet}); "
            "report encoding_error / material_missing rather than guessing encoding"
        ) from exc
    normalized = normalize_newlines(decoded)
    meta = inspect_text_health(normalized, raw_bytes=raw, path=path)
    meta["format"] = detect_format(path, normalized)
    return normalized, meta


def detect_format(path: Path, text: str = "") -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        return "docx"
    if ext in {".tex", ".ltx"}:
        return "latex"
    if ext in {".md", ".markdown", ".mdx"}:
        return "markdown"
    if ext in {".txt", ".text"}:
        if re.search(r"\\(?:documentclass|section|begin\{document\}|cite\{)", text):
            return "latex"
        if re.search(r"^#{1,6}\s+", text, re.MULTILINE):
            return "markdown"
        return "plain"
    if re.search(r"\\(?:documentclass|section|begin\{document\})", text):
        return "latex"
    if re.search(r"^#{1,6}\s+", text, re.MULTILINE):
        return "markdown"
    return "plain"


def _docx_paragraph_text(p_elem: ET.Element) -> tuple[str, str | None]:
    """Extract paragraph text and optional Word heading style."""
    style_name = None
    ppr = p_elem.find("w:pPr", WORD_NS)
    if ppr is not None:
        pstyle = ppr.find("w:pStyle", WORD_NS)
        if pstyle is not None:
            style_name = pstyle.attrib.get(f"{{{WORD_NS['w']}}}val")

    parts: list[str] = []
    for node in p_elem.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag == "t" and node.text:
            parts.append(node.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag in {"br", "cr"}:
            parts.append("\n")
    return "".join(parts), style_name


def _docx_table_markdown(tbl_elem: ET.Element) -> str:
    rows: list[list[str]] = []
    for tr in tbl_elem.findall("w:tr", WORD_NS):
        cells = []
        for tc in tr.findall("w:tc", WORD_NS):
            cell_texts = []
            for p in tc.findall("w:p", WORD_NS):
                txt, _ = _docx_paragraph_text(p)
                if txt.strip():
                    cell_texts.append(txt.strip())
            cells.append(" ".join(cell_texts).replace("|", "\\|"))
        if cells:
            rows.append(cells)
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    padded = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(padded[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
    for row in padded[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def extract_docx_text(path: Path) -> tuple[str, dict[str, Any]]:
    """Extract readable UTF-8 text from a .docx archive using Python stdlib only."""
    raw = path.read_bytes()
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"{path}: invalid or corrupted DOCX zip container") from exc

    with zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError(f"{path}: DOCX archive missing word/document.xml")
        doc_xml = zf.read("word/document.xml")
        root = ET.fromstring(doc_xml)
        body = root.find("w:body", WORD_NS)
        if body is None:
            raise ValueError(f"{path}: DOCX document.xml missing w:body")

        blocks: list[str] = []
        table_count = 0
        heading_count = 0
        for child in body:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                txt, style = _docx_paragraph_text(child)
                txt = txt.strip()
                if not txt:
                    continue
                if style and re.match(r"^(?:Heading|标题)\s*(\d)$", style, re.IGNORECASE):
                    level = int(re.search(r"(\d)", style).group(1))
                    heading_count += 1
                    blocks.append("#" * min(6, max(1, level)) + " " + txt)
                else:
                    blocks.append(txt)
            elif tag == "tbl":
                md_tbl = _docx_table_markdown(child)
                if md_tbl:
                    table_count += 1
                    blocks.append(md_tbl)

        footnote_count = 0
        if "word/footnotes.xml" in zf.namelist():
            fn_root = ET.fromstring(zf.read("word/footnotes.xml"))
            footnotes = []
            for fn in fn_root.findall("w:footnote", WORD_NS):
                fn_id = fn.attrib.get(f"{{{WORD_NS['w']}}}id", "")
                if fn_id in {"-1", "0"}:
                    continue
                fn_parts = []
                for p in fn.findall("w:p", WORD_NS):
                    txt, _ = _docx_paragraph_text(p)
                    if txt.strip():
                        fn_parts.append(txt.strip())
                if fn_parts:
                    footnote_count += 1
                    footnotes.append(f"[^{fn_id}]: " + " ".join(fn_parts))
            if footnotes:
                blocks.append("\n".join(footnotes))

    text = "\n\n".join(blocks) + ("\n" if blocks else "")
    meta = inspect_text_health(text, raw_bytes=raw, path=path)
    meta.update({
        "format": "docx_extracted_markdown",
        "docx_stats": {
            "blocks": len(blocks),
            "headings": heading_count,
            "tables": table_count,
            "footnotes": footnote_count,
        },
    })
    return text, meta


def load_manuscript(paths: list[Path]) -> tuple[str, dict[str, Any]]:
    """Load one or more manuscript files into a single exact UTF-8 source snapshot."""
    if not paths:
        raise ValueError("at least one input file is required")
    files_meta: list[dict[str, Any]] = []
    chunks: list[str] = []
    spans: list[dict[str, Any]] = []
    cursor = 0

    for idx, path in enumerate(paths):
        if not path.is_file():
            raise FileNotFoundError(f"input file does not exist: {path}")
        if path.suffix.lower() == ".docx":
            text, meta = extract_docx_text(path)
        else:
            text, meta = read_text_strict(path)
        if not text.strip():
            raise ValueError(f"input file contains no editable text: {path}")
        if idx > 0:
            sep = "\n\n"
            chunks.append(sep)
            cursor += len(sep)
        start = cursor
        chunks.append(text)
        cursor += len(text)
        spans.append({
            "file": path.name,
            "path": str(path),
            "start": start,
            "end": cursor,
            "format": meta["format"],
        })
        files_meta.append(meta)

    combined = "".join(chunks)
    return combined, {
        "file_count": len(paths),
        "primary_format": files_meta[0]["format"],
        "files": files_meta,
        "file_spans": spans,
        "combined_sha256": hashlib.sha256(combined.encode("utf-8")).hexdigest(),
        "healthy": all(item["healthy"] for item in files_meta),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, nargs="+", type=Path, help="Input manuscript file(s)")
    parser.add_argument("--out", required=True, type=Path, help="Output UTF-8 text snapshot path")
    parser.add_argument("--meta", type=Path, help="Optional JSON metadata output path")
    args = parser.parse_args()
    try:
        text, meta = load_manuscript(args.input)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    if args.meta:
        args.meta.parent.mkdir(parents=True, exist_ok=True)
        args.meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "out": str(args.out), "healthy": meta["healthy"], "format": meta["primary_format"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
