#!/usr/bin/env python3
"""Locate literal text in parsed PDF blocks and return page and line anchors."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata


PRINT_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"})


def find_quotes(document, quote, first_page=1, last_page=None, limit=25, text_layer="active", match_mode="literal"):
    def searchable(value):
        if match_mode == "typography":
            value = unicodedata.normalize("NFC", value).translate(PRINT_LIGATURES)
        return " ".join(value.split())

    quote = " ".join(quote.split())
    if not quote:
        raise ValueError("quote must contain text")
    pattern = re.compile(re.escape(searchable(quote)), re.IGNORECASE)
    hits = []
    total = 0
    for page in document["pages"]:
        number = page["page"]
        if number < first_page or (last_page is not None and number > last_page):
            continue
        active = page["blocks"]
        original = page.get("original_text_blocks_preserved")
        original = original if original is not None else active
        if text_layer == "original":
            selected_blocks = [("original", block) for block in original
                               if block.get("source") != "tesseract_ocr"]
        else:
            selected_blocks = [("ocr" if block.get("source") == "tesseract_ocr" else "original", block)
                               for block in active]
            if text_layer == "both":
                active_ids = {block["id"] for block in active}
                selected_blocks.extend(("original", block) for block in original if block["id"] not in active_ids)
        for layer, block in selected_blocks:
            if block["type"] != "text":
                continue
            pieces, spans = [], []
            cursor = 0
            for line in block["lines"]:
                text = searchable(line["text"])
                if not text:
                    continue
                pieces.append(text)
                spans.append((cursor, cursor + len(text), line))
                cursor += len(text) + 1
            for match in pattern.finditer(" ".join(pieces)):
                total += 1
                if len(hits) >= limit:
                    continue
                selected = [line for start, end, line in spans
                            if start < match.end() and end > match.start()]
                hits.append({
                    "pdf_page": number, "block_id": block["id"],
                    "role": block.get("role"), "source": block.get("source"), "text_layer": layer, "quote": match.group(),
                    "lines": [{"line_id": line["id"], "bbox": line["bbox"], "text": line["text"]}
                              for line in selected],
                })
    return {"source_sha256": document["source"]["sha256"], "query": quote, "text_layer": text_layer,
            "match_mode": match_mode,
            "match_count": total, "truncated": total > len(hits), "matches": hits}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document", required=True, type=Path, help="parse_pdf.py document.json")
    parser.add_argument("--quote", required=True, help="Literal text. Matching ignores case and whitespace")
    parser.add_argument("--first-page", type=int, default=1)
    parser.add_argument("--last-page", type=int)
    parser.add_argument("--limit", type=int, default=25, help="Maximum anchors to emit")
    parser.add_argument("--match-mode", choices=("literal", "typography"), default="literal",
                        help="Typography mode also matches print ligatures and canonically equivalent accents")
    parser.add_argument("--text-layer", choices=("active", "original", "both"), default="active")
    parser.add_argument("--source-pdf", type=Path, help="Verify the indexed PDF fingerprint against this original file")
    args = parser.parse_args()
    if args.first_page < 1 or (args.last_page is not None and args.last_page < args.first_page) or args.limit < 1:
        parser.error("require positive limit and a valid one-based page range")
    try:
        document = json.loads(args.document.read_text(encoding="utf-8-sig"))
        if args.source_pdf:
            digest = hashlib.sha256()
            with args.source_pdf.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != document["source"]["sha256"]:
                raise ValueError("source PDF SHA-256 differs from the document index")
        result = find_quotes(document, args.quote, args.first_page, args.last_page, args.limit,
                             args.text_layer, args.match_mode)
        result["source_pdf_verified"] = bool(args.source_pdf)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print("Cannot locate evidence: {}".format(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
