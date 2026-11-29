#!/usr/bin/env python3
"""Index a PDF into page-delimited JSONL with source provenance.

Requires Python 3 and Poppler's pdftotext. No third-party Python packages.
"""

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata


class PdfIndexError(RuntimeError):
    """Known indexing failure."""


class PdfOutputError(RuntimeError):
    """Output serialization or replacement failure."""


_LIGATURES = str.maketrans({
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
})
_WHITESPACE = re.compile(r"\s+")


def canonical_quote(text):
    """Normalize only canonical composition, PDF ligatures, and whitespace."""
    if not isinstance(text, str):
        raise PdfIndexError("quote/text must be a string")
    text = unicodedata.normalize("NFC", text).translate(_LIGATURES)
    return _WHITESPACE.sub(" ", text).strip()


def source_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _extract_pages_pymupdf(pdf_path, layout=False):
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as _pdf_mod  # type: ignore
            except ImportError:
                import fitz as _pdf_mod  # type: ignore
    except ImportError as exc:
        raise PdfIndexError("PyMuPDF is not installed: {}".format(exc))
    try:
        doc = _pdf_mod.open(str(pdf_path))
    except Exception as exc:
        raise PdfIndexError("PyMuPDF could not open {}: {}".format(pdf_path, exc))
    try:
        if getattr(doc, "needs_pass", False):
            raise PdfIndexError("PDF is encrypted and requires a password: {}".format(pdf_path))
        pages = []
        for idx in range(doc.page_count):
            page = doc.load_page(idx)
            text = page.get_text("text", sort=bool(layout)) or ""
            pages.append(text)
    finally:
        doc.close()
    return pages, ""


def extract_pages_with_backend(pdf_path, layout=False, timeout=120.0, backend="auto"):
    if backend not in ("auto", "pdftotext", "pymupdf"):
        raise PdfIndexError("unsupported backend: {}".format(backend))
    if backend in ("auto", "pdftotext") and shutil.which("pdftotext"):
        command = ["pdftotext", "-enc", "UTF-8"]
        if layout:
            command.append("-layout")
        command.extend([str(pdf_path), "-"])
        try:
            process = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                timeout=timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise PdfIndexError("pdftotext failed to run for {}: {}".format(pdf_path, exc))

        if process.returncode != 0:
            diagnostic = process.stderr.decode("utf-8", "replace").strip()
            raise PdfIndexError(
                "pdftotext exited {} for {}: {}".format(
                    process.returncode, pdf_path, diagnostic[-4000:]
                )
            )
        try:
            text = process.stdout.decode("utf-8", "strict")
        except UnicodeDecodeError:
            raise PdfIndexError("pdftotext returned invalid UTF-8 for {}".format(pdf_path))

        if not text:
            pages = []
        else:
            pages = text.split("\f")
            if text.endswith("\f"):
                pages.pop()
        warning = process.stderr.decode("utf-8", "replace").strip()
        label = "pdftotext-layout" if layout else "pdftotext"
        return pages, warning, label

    if backend in ("auto", "pymupdf"):
        pages, warning = _extract_pages_pymupdf(pdf_path, layout=layout)
        label = "pymupdf-layout" if layout else "pymupdf"
        return pages, warning, label

    raise PdfIndexError("pdftotext is not available on PATH for {}".format(pdf_path))


def extract_pages(pdf_path, layout=False, timeout=120.0, backend="auto"):
    pages, warning, _label = extract_pages_with_backend(
        pdf_path, layout=layout, timeout=timeout, backend=backend
    )
    return pages, warning


def write_jsonl_atomic(records, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(destination.parent),
            prefix=destination.name + ".",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_name = stream.name
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False))
                stream.write("\n")
        os.replace(temporary_name, str(destination))
    except Exception as exc:
        if temporary_name:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
        raise PdfOutputError("cannot write {}: {}".format(destination, exc))


def build_parser():
    parser = argparse.ArgumentParser(
        description="Extract a PDF to JSONL with one text record per 1-based PDF page."
    )
    parser.add_argument("--pdf", required=True, help="Input PDF path")
    parser.add_argument("--output", required=True, help="Output JSONL path")
    parser.add_argument(
        "--source-id",
        default=None,
        help="Optional source ID to copy into the index header (for example src-1)",
    )
    parser.add_argument(
        "--layout",
        action="store_true",
        help="Preserve layout ordering (pdftotext -layout or PyMuPDF sort=True); useful for tables",
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "pdftotext", "pymupdf"),
        default="auto",
        help="PDF text backend: auto prefers pdftotext and falls back silently to PyMuPDF",
    )
    parser.add_argument("--timeout", type=float, default=120.0, help="pdftotext timeout in seconds")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        pdf_path = Path(args.pdf).expanduser().resolve(strict=True)
        if not pdf_path.is_file():
            raise PdfIndexError("input is not a file: {}".format(pdf_path))
        if args.timeout <= 0:
            raise PdfIndexError("timeout must be positive")
        destination = Path(args.output).expanduser().resolve()
        if destination == pdf_path:
            raise PdfIndexError("output must not overwrite the input PDF")

        pages, warning, extraction_label = extract_pages_with_backend(
            pdf_path, layout=args.layout, timeout=args.timeout, backend=args.backend
        )
        sha256 = source_sha256(pdf_path)
        header = {
            "record_type": "source",
            "source_id": args.source_id,
            "file_name": pdf_path.name,
            "sha256": sha256,
            "extraction": extraction_label,
            "page_count": len(pages),
            "text_character_count": sum(len(page) for page in pages),
            "tool_warning": warning or None,
        }
        records = [header]
        for number, text in enumerate(pages, 1):
            records.append({
                "record_type": "page",
                "page": number,
                "text": text,
                "text_character_count": len(text),
            })
        write_jsonl_atomic(records, destination)
        print(json.dumps({
            "ok": True,
            "output": str(destination),
            "file_name": pdf_path.name,
            "sha256": sha256,
            "pages": len(pages),
            "text_characters": header["text_character_count"],
            "extraction": header["extraction"],
            "warning": "no text layer detected; render/OCR is required before scientific reading"
            if header["text_character_count"] == 0 else warning or None,
        }, ensure_ascii=False))
        return 0
    except PdfIndexError as exc:
        print("PDF index error: {}".format(exc), file=sys.stderr)
        return 3
    except PdfOutputError as exc:
        print("PDF index output error: {}".format(exc), file=sys.stderr)
        return 6
    except (OSError, ValueError) as exc:
        print("PDF index input/tool error: {}".format(exc), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
