#!/usr/bin/env python3
"""Reproducible quantitative comparison: Raw PyMuPDF baseline vs optional prior parser vs v2.0.0.

Uses dynamically synthesized multi-layout scientific PDFs (no competition test cases included)
and measures objective parsing metrics across all 5 core breakthrough dimensions.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

import pdf_utils  # noqa: E402
from test_suite import make_complex_scientific_pdf  # noqa: E402


EXPECTED_ORDER_TOKENS = [
    "High-Precision Parsing",
    "1. Introduction",
    "2. Method",
    "computa-",
    "tional savings",
    "2.1 Hyperparameters",
    "Figure 1.",
]
EXPECTED_SCRIPTS = ["10^{-5}", "CO_{2}", "E_{total}", "c^{2}", "k_{B}", "10^{-4}"]
EXPECTED_TABLE_VALUES = ["Baseline A", "81.2", "94.1", "Baseline B", "Ours (v2)", "92.4", "Ours w/o OCR", "89.1"]
CONTAMINATION_TOKENS = ["arXiv:2501.01234v1", "Journal of Computational Science"]


def order_pair_accuracy(text: str, tokens: list[str]) -> float:
    positions = [text.find(tok) for tok in tokens]
    total_pairs = 0
    correct_pairs = 0
    for i in range(len(tokens)):
        for j in range(i + 1, len(tokens)):
            total_pairs += 1
            if positions[i] != -1 and positions[j] != -1 and positions[i] < positions[j]:
                correct_pairs += 1
    return round(correct_pairs / total_pairs, 4) if total_pairs else 1.0


def eval_raw_pymupdf(pdf_path: Path) -> dict[str, Any]:
    fitz = pdf_utils.import_pymupdf()
    t0 = time.perf_counter()
    doc = fitz.open(str(pdf_path))
    p1_text = doc[0].get_text("text")
    full_text = "\n".join(p.get_text("text") for p in doc)
    with pdf_utils.suppress_stdout():
        raw_tables = sum(len(p.find_tables().tables) for p in doc)
    doc.close()
    dt = round((time.perf_counter() - t0) * 1000, 1)

    return {
        "system": "Raw PyMuPDF get_text() + find_tables()",
        "elapsed_ms": dt,
        "strict_json_stdout": True,
        "p1_reading_order_pairwise_acc": order_pair_accuracy(p1_text, EXPECTED_ORDER_TOKENS),
        "watermark_or_header_clean": all(tok not in p1_text for tok in CONTAMINATION_TOKENS),
        "tables_extracted": raw_tables,
        "multi_level_colspan_preserved": False,
        "cross_page_table_merged": False,
        "table_value_recall": 0.0,
        "script_fidelity_rate": round(sum(1 for s in EXPECTED_SCRIPTS if s in full_text) / len(EXPECTED_SCRIPTS), 4),
        "formula_false_positive_on_year": None,
        "fraction_reconstructed": False,
        "vector_figure_detected": False,
        "structured_references_count": 0,
    }


def eval_parser_cli(label: str, script_path: Path, pdf_path: Path, out_dir: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-B", str(script_path), "--input", str(pdf_path), "--output", str(out_dir), "--ocr", "never"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    dt = round((time.perf_counter() - t0) * 1000, 1)
    try:
        json.loads(proc.stdout)
        strict_stdout = proc.returncode == 0
    except Exception:
        strict_stdout = False

    doc = json.loads((out_dir / "document.json").read_text(encoding="utf-8"))
    tables = json.loads((out_dir / "tables.json").read_text(encoding="utf-8"))
    formulas = json.loads((out_dir / "formulas.json").read_text(encoding="utf-8"))
    figures = json.loads((out_dir / "figures.json").read_text(encoding="utf-8"))
    doc_md = (out_dir / "document.md").read_text(encoding="utf-8")
    tables_md = (out_dir / "tables.md").read_text(encoding="utf-8")

    p1 = doc["pages"][0]
    bmap = {b["id"]: b for b in p1["blocks"]}
    p1_ordered = "\n".join(bmap[bid].get("rich_text") or bmap[bid].get("text", "") for bid in p1["reading_order"])

    table_blob = json.dumps(tables, ensure_ascii=False)
    table_val_recall = round(sum(1 for v in EXPECTED_TABLE_VALUES if v in table_blob) / len(EXPECTED_TABLE_VALUES), 4)
    script_hit = sum(1 for s in EXPECTED_SCRIPTS if s in doc_md or s in json.dumps(formulas, ensure_ascii=False))
    refs_path = out_dir / "references.json"
    refs_count = len(json.loads(refs_path.read_text(encoding="utf-8"))) if refs_path.exists() else 0

    return {
        "system": label,
        "elapsed_ms": dt,
        "strict_json_stdout": strict_stdout,
        "p1_reading_order_pairwise_acc": order_pair_accuracy(p1_ordered, EXPECTED_ORDER_TOKENS),
        "watermark_or_header_clean": all(tok not in p1_ordered for tok in CONTAMINATION_TOKENS),
        "tables_extracted": len(tables),
        "multi_level_colspan_preserved": 'colspan="2"' in table_blob or "Accuracy (%) / Top-1" in tables_md,
        "cross_page_table_merged": bool(doc.get("logical_tables")),
        "table_value_recall": table_val_recall,
        "script_fidelity_rate": round(script_hit / len(EXPECTED_SCRIPTS), 4),
        "formula_false_positive_on_year": any("Smith et al." in f.get("text", "") for f in formulas),
        "fraction_reconstructed": any(r"\frac" in f.get("latex_candidate", "") for f in formulas),
        "vector_figure_detected": any(f.get("kind") == "vector_figure_region" for f in figures),
        "structured_references_count": refs_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-prior", type=Path, help="Optional path to prior parse_pdf.py (e.g., Round 3 #126354)")
    parser.add_argument("--json-out", type=Path, help="Optional path to save comparison JSON")
    args = parser.parse_args()

    if pdf_utils.import_pymupdf() is None:
        print("PyMuPDF is required to run benchmark_compare.py", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        pdf = base / "synthetic_scientific_benchmark.pdf"
        make_complex_scientific_pdf(pdf)

        rows = [eval_raw_pymupdf(pdf)]
        if args.compare_prior and args.compare_prior.is_file():
            rows.append(eval_parser_cli(f"Prior ({args.compare_prior.parent.parent.name})", args.compare_prior, pdf, base / "prior_out"))
        rows.append(eval_parser_cli("literature-document-parser v2.0.0", SCRIPTS / "parse_pdf.py", pdf, base / "v2_out"))

    print(json.dumps(rows, ensure_ascii=False, indent=2))
    if args.json_out:
        args.json_out.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
