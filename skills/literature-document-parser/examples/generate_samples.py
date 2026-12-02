#!/usr/bin/env python3
"""Generate 3 reproducible synthetic scientific PDF samples for local evaluation & demos.

Note: These are synthetic fixtures only, NOT official competition test cases.
Requires PyMuPDF (pip install pymupdf).
"""

from __future__ import annotations

import argparse
import sys
sys.dont_write_bytecode = True
from pathlib import Path


def build_samples(out_dir: Path) -> list[Path]:
    try:
        import pymupdf  # type: ignore
    except ImportError:
        import fitz as pymupdf  # type: ignore

    out_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    # Sample 1: Multi-column paper with Booktabs cross-page table, footnotes, formulas, and references
    p_multi = out_dir / "sample_01_multicolumn_booktabs.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((45, 32), "Journal of Synthetic Benchmarks 10 (2025) 1-12", fontsize=8)
    p1.insert_text((18, 580), "arXiv:2501.99999v1 [cs.CL] 10 Jan 2025", fontsize=9, rotate=90)
    p1.insert_text((115, 84), "Layout-Aware Scientific Document Parsing", fontsize=15)
    p1.insert_text((200, 108), "Alice Zhang", fontsize=10)
    p1.insert_text((256, 103), "1", fontsize=7)
    p1.insert_text((263, 108), ", Bob Li", fontsize=10)
    p1.insert_text((160, 124), "1 Institute of AI, Beijing", fontsize=8.5)
    p1.insert_text((45, 152), "Abstract", fontsize=11)
    p1.insert_text((45, 168), "Our parser achieves 10", fontsize=9.5)
    p1.insert_text((144, 163), "-5", fontsize=6.5)
    p1.insert_text((155, 168), " error on CO", fontsize=9.5)
    p1.insert_text((212, 171), "2", fontsize=6.5)
    p1.insert_text((220, 168), " layouts across two-column documents.", fontsize=9.5)
    p1.insert_text((45, 210), "1. Introduction", fontsize=11)
    p1.insert_text((45, 228), "Scientific PDFs rely on dense multi-", fontsize=9.5)
    p1.insert_text((315, 210), "column layouts and Booktabs tables.", fontsize=9.5)
    p1.insert_text((65, 265), "E", fontsize=10)
    p1.insert_text((73, 268), "total", fontsize=6.5)
    p1.insert_text((92, 265), "= m c", fontsize=10)
    p1.insert_text((120, 260), "2", fontsize=6.5)
    p1.insert_text((255, 265), "(1)", fontsize=9.5)
    p1.draw_line((45, 760), (160, 760), width=0.5)
    p1.insert_text((45, 774), "1 Corresponding author: alice@example.org", fontsize=7.5)

    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((45, 32), "Journal of Synthetic Benchmarks 10 (2025) 1-12", fontsize=8)
    p2.insert_text((45, 80), "Table 1. Synthetic multi-level benchmark.", fontsize=9.5)
    p2.draw_line((45, 92), (550, 92), width=1.2)
    p2.insert_text((50, 108), "Model", fontsize=9)
    p2.insert_text((220, 108), "Metrics (%)", fontsize=9)
    p2.draw_line((170, 114), (360, 114), width=0.6)
    p2.insert_text((178, 128), "Top-1", fontsize=9)
    p2.insert_text((285, 128), "Top-5", fontsize=9)
    p2.draw_line((45, 134), (550, 134), width=0.8)
    p2.insert_text((50, 150), "Baseline", fontsize=9)
    p2.insert_text((178, 150), "81.2", fontsize=9)
    p2.insert_text((285, 150), "94.1", fontsize=9)
    p2.draw_line((45, 162), (550, 162), width=1.2)
    p2.insert_text((45, 210), "References", fontsize=11)
    p2.insert_text((45, 230), "[1] J. Smith. Synthetic Parsing Demo. 2024.", fontsize=9)
    doc.save(str(p_multi))
    doc.close()
    created.append(p_multi)

    # Sample 2: Shaded header / zebra-row table with wrapped cell text
    p_shaded = out_dir / "sample_02_shaded_wrapped_table.pdf"
    doc = pymupdf.open()
    ps = doc.new_page(width=595, height=842)
    ps.insert_text((45, 75), "Table 2. Shaded table with wrapped method name.", fontsize=9.5)
    ps.draw_rect(pymupdf.Rect(45, 88, 540, 108), fill=(0.88, 0.90, 0.94), width=0)
    for x, lbl in ((52, "Architecture"), (260, "Accuracy"), (410, "Latency")):
        ps.insert_text((x, 102), lbl, fontsize=9)
    ps.insert_text((52, 124), "Hierarchical", fontsize=9)
    ps.insert_text((260, 124), "93.8%", fontsize=9)
    ps.insert_text((410, 124), "14.2 ms", fontsize=9)
    ps.insert_text((52, 136), "Transformer", fontsize=9)
    ps.draw_rect(pymupdf.Rect(45, 144, 540, 164), fill=(0.95, 0.95, 0.95), width=0)
    ps.insert_text((52, 158), "Linear Baseline", fontsize=9)
    ps.insert_text((260, 158), "85.1%", fontsize=9)
    ps.insert_text((410, 158), "5.0 ms", fontsize=9)
    doc.save(str(p_shaded))
    doc.close()
    created.append(p_shaded)

    # Sample 3: IEEE-style running header rule + two-column body (anti-false-positive layout)
    p_rules = out_dir / "sample_03_header_divider_layout.pdf"
    doc = pymupdf.open()
    pr = doc.new_page(width=595, height=842)
    pr.insert_text((45, 42), "IEEE Synthetic Journal (2025)", fontsize=8)
    pr.draw_line((45, 52), (550, 52), width=0.8)
    pr.insert_text((45, 90), "1. Overview", fontsize=11)
    pr.insert_text((45, 110), "Left column text below header rule.", fontsize=9.5)
    pr.insert_text((315, 90), "2. Experiments", fontsize=11)
    pr.insert_text((315, 110), "Right column text remains separated.", fontsize=9.5)
    pr.draw_line((45, 360), (550, 360), width=0.8)
    doc.save(str(p_rules))
    doc.close()
    created.append(p_rules)

    return created


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory to write synthetic sample PDFs")
    args = parser.parse_args()
    paths = build_samples(args.output_dir.expanduser().resolve())
    for p in paths:
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
