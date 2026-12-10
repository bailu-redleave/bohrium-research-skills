#!/usr/bin/env python3
"""Comprehensive end-to-end test suite for literature-document-parser v2.0.0."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import formula_engine  # noqa: E402
import layout_engine  # noqa: E402
import ocr_engine  # noqa: E402
import pdf_utils  # noqa: E402
import table_engine  # noqa: E402

PARSE_CLI = SCRIPTS / "parse_pdf.py"
EVIDENCE_CLI = SCRIPTS / "find_evidence.py"
RENDER_CLI = SCRIPTS / "render_inspect.py"
VALIDATE_CLI = SCRIPTS / "validate_result.py"

SIMPLE_TEXT = "This is a synthetic page with enough text to verify extraction and evidence anchors."


def make_minimal_pdf(path: Path) -> None:
    stream = ("BT /F1 12 Tf 50 700 Td (" + SIMPLE_TEXT + ") Tj ET").encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data = b"%PDF-1.4\n"
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += str(number).encode() + b" 0 obj\n" + obj + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    data += b"".join(("%010d 00000 n \n" % offset).encode() for offset in offsets[1:])
    data += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF\n"
    path.write_bytes(data)


def make_complex_scientific_pdf(path: Path) -> None:
    fitz = pdf_utils.import_pymupdf()
    assert fitz is not None
    doc = fitz.open()

    # Page 1: Journal banner, arXiv rotated watermark, 2-line title, authors, affiliation,
    # abstract with 10^-5 & CO_2, 2-column body with large internal gap, display eq (1),
    # stacked fraction eq (2), year (2023) & citation [12] non-formulas, cross-col hyphenation,
    # vector figure + caption, footnote rule + footnote, page number.
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((45, 32), "Journal of Computational Science 42 (2025) 101-118", fontsize=8)
    p1.insert_text((450, 32), "DOI: 10.1000/jcs.2025.001", fontsize=8)
    p1.insert_text((18, 600), "arXiv:2501.01234v1 [cs.CL] 15 Jan 2025", fontsize=9, rotate=90)
    p1.insert_text((110, 82), "High-Precision Parsing of Multi-Column Scientific", fontsize=15)
    p1.insert_text((170, 102), "Documents with Complex Tables", fontsize=15)
    p1.insert_text((165, 126), "Alice Zhang", fontsize=10)
    p1.insert_text((222, 121), "1*", fontsize=7)
    p1.insert_text((232, 126), ", Bob Li", fontsize=10)
    p1.insert_text((268, 121), "2", fontsize=7)
    p1.insert_text((140, 142), "1 Institute of AI, Beijing; 2 Dept. of Physics, Shanghai", fontsize=8.5)
    p1.insert_text((45, 168), "Abstract", fontsize=11)
    p1.insert_text((45, 184), "We propose a layout-aware extraction pipeline achieving 10", fontsize=9.5)
    p1.insert_text((295, 179), "-5", fontsize=6.5)
    p1.insert_text((305, 184), " error on CO", fontsize=9.5)
    p1.insert_text((362, 187), "2", fontsize=6.5)
    p1.insert_text((370, 184), " benchmarks across multi-column papers.", fontsize=9.5)

    # Interleaved PDF content stream order (mimics real typesetters that emit top-to-bottom across columns!)
    p1.insert_text((45, 225), "1. Introduction", fontsize=11.5)
    p1.insert_text((315, 225), "tional savings over naive baselines.", fontsize=9.5)
    p1.insert_text((45, 245), "Modern scientific literature relies on dense", fontsize=9.5)
    p1.insert_text((315, 245), "Right column paragraph one continues here", fontsize=9.5)
    p1.insert_text((45, 259), "layouts as shown in Smith et al. (2023)", fontsize=9.5)
    p1.insert_text((315, 259), "with strict column separation required.", fontsize=9.5)
    p1.insert_text((45, 273), "and earlier benchmarks [12].", fontsize=9.5)
    p1.insert_text((45, 335), "2. Method", fontsize=11.5)
    p1.insert_text((315, 335), "2.1 Hyperparameters", fontsize=10.5)
    p1.insert_text((45, 355), "The core energy function is defined as:", fontsize=9.5)
    p1.insert_text((315, 355), "We set learning rate to 3 x 10", fontsize=9.5)
    p1.insert_text((441, 350), "-4", fontsize=6.5)
    p1.insert_text((451, 355), " with batch", fontsize=9.5)
    p1.insert_text((315, 369), "size 64 and evaluate across three folds.", fontsize=9.5)
    p1.insert_text((65, 380), "E", fontsize=10)
    p1.insert_text((73, 383), "total", fontsize=6.5)
    p1.insert_text((92, 380), "= m c", fontsize=10)
    p1.insert_text((120, 375), "2", fontsize=6.5)
    p1.insert_text((128, 380), "+ k", fontsize=10)
    p1.insert_text((145, 383), "B", fontsize=6.5)
    p1.insert_text((153, 380), "T", fontsize=10)
    p1.insert_text((255, 380), "(1)", fontsize=9.5)

    # Stacked fraction equation (2)
    p1.insert_text((100, 408), "a + b", fontsize=9.5)
    p1.draw_line((95, 413), (140, 413), width=0.6)
    p1.insert_text((98, 425), "c + 1", fontsize=9.5)
    p1.insert_text((255, 416), "(2)", fontsize=9.5)

    p1.insert_text((45, 452), "This formulation yields significant computa-", fontsize=9.5)

    # Vector figure + spanning caption
    p1.draw_rect(fitz.Rect(80, 500, 515, 590), color=(0.2, 0.2, 0.2), width=1)
    p1.draw_line((100, 570), (490, 515), color=(0.1, 0.4, 0.8), width=1.5)
    p1.insert_text((45, 610), "Figure 1. Overview of the two-column vector pipeline architecture.", fontsize=9)

    # Footnote rule + footnote
    p1.draw_line((45, 760), (160, 760), width=0.5)
    p1.insert_text((45, 774), "* Corresponding author: alice@example.edu", fontsize=7.5)
    p1.insert_text((290, 815), "1", fontsize=8.5)

    # Page 2: Booktabs 3-line table with cmidrule 2-level spanning header + footnote
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((45, 32), "Journal of Computational Science 42 (2025) 101-118", fontsize=8)
    p2.insert_text((45, 80), "Table 1. Benchmark results across datasets (higher is better).", fontsize=9.5)
    p2.draw_line((45, 92), (550, 92), width=1.2)
    p2.insert_text((50, 108), "Model", fontsize=9)
    p2.insert_text((215, 108), "Accuracy (%)", fontsize=9)
    p2.insert_text((410, 108), "Speed", fontsize=9)
    p2.draw_line((170, 114), (345, 114), width=0.6)
    p2.draw_line((365, 114), (545, 114), width=0.6)
    p2.insert_text((178, 128), "Top-1", fontsize=9)
    p2.insert_text((275, 128), "Top-5", fontsize=9)
    p2.insert_text((375, 128), "ms/page", fontsize=9)
    p2.insert_text((470, 128), "Memory", fontsize=9)
    p2.draw_line((45, 134), (550, 134), width=0.8)
    y = 150
    for r in [
        ("Baseline A", "81.2", "94.1", "45.0", "1.2 GB"),
        ("Baseline B", "84.7", "95.8", "62.3", "2.1 GB"),
        ("Ours (v2)", "92.4", "98.6", "18.5", "0.8 GB"),
    ]:
        for x, val in zip((50, 178, 275, 375, 470), r):
            p2.insert_text((x, y), val, fontsize=9)
        y += 18
    p2.draw_line((45, y - 6), (550, y - 6), width=1.2)
    p2.insert_text((45, y + 10), "a Measured on single CPU thread without GPU acceleration.", fontsize=7.5)
    p2.insert_text((290, 815), "2", fontsize=8.5)

    # Page 3: Table 1 (continued) + References
    p3 = doc.new_page(width=595, height=842)
    p3.insert_text((45, 32), "Journal of Computational Science 42 (2025) 101-118", fontsize=8)
    p3.insert_text((45, 80), "Table 1 (continued). Additional ablation rows.", fontsize=9.5)
    p3.draw_line((45, 92), (550, 92), width=1.2)
    for x, val in zip((50, 178, 275, 375, 470), ("Model", "Top-1", "Top-5", "ms/page", "Memory")):
        p3.insert_text((x, 108), val, fontsize=9)
    p3.draw_line((45, 114), (550, 114), width=0.8)
    for x, val in zip((50, 178, 275, 375, 470), ("Ours w/o OCR", "89.1", "97.2", "14.2", "0.7 GB")):
        p3.insert_text((x, 130), val, fontsize=9)
    p3.draw_line((45, 142), (550, 142), width=1.2)

    p3.insert_text((45, 210), "References", fontsize=11.5)
    p3.insert_text((45, 232), "[1] J. Smith, A. Doe. Layout Analysis Revisited. NeurIPS, 2023. DOI: 10.1000/ref.1", fontsize=9)
    p3.insert_text((45, 250), "[2] L. Wang et al. Three-Line Table Parsing. CVPR, 2024.", fontsize=9)
    p3.insert_text((290, 815), "3", fontsize=8.5)

    doc.save(str(path))
    doc.close()


class LiteratureDocumentParserV2Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.simple_pdf = self.base / "demo.pdf"
        make_minimal_pdf(self.simple_pdf)

    def run_cli(self, script: Path, args: list[str], expected: int = 0) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            [sys.executable, "-B", str(script), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, expected, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return proc

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_end_to_end_complex_scientific_pdf(self) -> None:
        pdf = self.base / "complex_paper.pdf"
        out = self.base / "parsed_complex"
        make_complex_scientific_pdf(pdf)

        proc = self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        # Strict JSON stdout (no PyMuPDF layout hint leakage!)
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["status"], "success")
        self.assertEqual(summary["parser_version"], pdf_utils.VERSION)
        self.assertEqual(summary["tables"], 2)
        self.assertEqual(summary["logical_tables"], 1)
        self.assertEqual(summary["references"], 2)
        self.assertEqual(summary["warnings"], 0)

        doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
        # Front-matter metadata
        meta = doc["paper_metadata"]
        self.assertIn("High-Precision Parsing", meta["title"])
        self.assertIn("Complex Tables", meta["title"])
        self.assertTrue(meta["authors"])
        self.assertTrue(meta["affiliations"])
        self.assertEqual(meta["doi"], "10.1000/jcs.2025.001")
        self.assertEqual(meta["arxiv_id"], "arXiv:2501.01234v1")
        self.assertIn("10^{-5}", meta["abstract"])
        self.assertIn("CO_{2}", meta["abstract"])

        # Reading order: two columns strictly ordered, watermark/header excluded
        p1 = doc["pages"][0]
        self.assertEqual(p1["column_count_detected"], 2)
        bmap = {b["id"]: b for b in p1["blocks"]}
        ordered_texts = [bmap[bid]["text"] for bid in p1["reading_order"]]
        joined = "\n".join(ordered_texts)
        self.assertNotIn("arXiv:2501.01234v1", joined)
        self.assertNotIn("Journal of Computational Science", joined)
        idx_method = next(i for i, t in enumerate(ordered_texts) if "2. Method" in t)
        idx_computa = next(i for i, t in enumerate(ordered_texts) if "computa-" in t)
        idx_tional = next(i for i, t in enumerate(ordered_texts) if "tional savings" in t)
        idx_hyper = next(i for i, t in enumerate(ordered_texts) if "2.1 Hyperparameters" in t)
        self.assertLess(idx_method, idx_computa)
        self.assertEqual(idx_computa + 1, idx_tional)
        self.assertLess(idx_tional, idx_hyper)

        # Cross-column hyphenation link
        self.assertTrue(any(c["kind"] == "hyphen_break" for c in doc["continuations"]))

        # Sections: affiliation NOT misclassified as Section 1
        sections = json.loads((out / "sections.json").read_text(encoding="utf-8"))
        sec_titles = [s["title"] for s in sections]
        self.assertIn("1. Introduction", sec_titles)
        self.assertIn("2. Method", sec_titles)
        self.assertIn("2.1 Hyperparameters", sec_titles)
        self.assertIn("References", sec_titles)
        self.assertFalse(any("Institute of AI" in t for t in sec_titles))

        # Tables: Booktabs 3-line + cmidrule colspan="2" + footnote + cross-page merge
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tables), 2)
        t1, t2 = tables[0], tables[1]
        self.assertEqual(t1["engine"], "booktabs_vector_rules")
        self.assertEqual(t1["column_count"], 5)
        self.assertEqual(t1["column_headers"], ["Model", "Accuracy (%) / Top-1", "Accuracy (%) / Top-5", "Speed / ms/page", "Speed / Memory"])
        self.assertIn('colspan="2"', t1["html"])
        self.assertTrue(t1.get("footnotes"))
        self.assertEqual(t2["continuation_of"], t1["id"])
        self.assertEqual(len(doc["logical_tables"]), 1)
        lt = doc["logical_tables"][0]
        self.assertEqual(lt["pages"], [2, 3])
        # Repeated header stripped -> 2 header rows + 3 p2 rows + 1 p3 row = 6 rows
        self.assertEqual(len(lt["rows"]), 6)

        # Formulas: (1) with sub/sup + (2) stacked fraction; NO false positive on (2023) or [12]!
        formulas = json.loads((out / "formulas.json").read_text(encoding="utf-8"))
        eq_nums = {f.get("equation_number") for f in formulas}
        self.assertIn("1", eq_nums)
        self.assertIn("2", eq_nums)
        self.assertFalse(any("Smith et al." in f.get("text", "") for f in formulas))
        eq1 = next(f for f in formulas if f.get("equation_number") == "1")
        self.assertIn("E_{total}", eq1["latex_candidate"])
        self.assertIn("c^{2}", eq1["latex_candidate"])
        self.assertIn("k_{B}", eq1["latex_candidate"])
        eq2 = next(f for f in formulas if f.get("equation_number") == "2")
        self.assertIn(r"\frac{a + b}{c + 1}", eq2["latex_candidate"])

        # Vector figure paired with Figure 1 caption
        figures = json.loads((out / "figures.json").read_text(encoding="utf-8"))
        vfigs = [f for f in figures if f["kind"] == "vector_figure_region"]
        self.assertTrue(vfigs)
        fig1_cap = next(f for f in figures if f["kind"] == "caption" and f.get("caption_kind") == "figure")
        self.assertEqual(fig1_cap["nearest_image_id"], vfigs[0]["id"])

        # Segmented references with DOI
        refs = json.loads((out / "references.json").read_text(encoding="utf-8"))
        self.assertEqual(len(refs), 2)
        self.assertEqual(refs[0]["label"], "1")
        self.assertEqual(refs[0]["doi"], "10.1000/ref.1")

        # Targeted render_inspect crop test
        crop_dir = self.base / "crops"
        rproc = self.run_cli(RENDER_CLI, ["--pdf", str(pdf), "--parsed-dir", str(out), "--target", t1["id"], "--output", str(crop_dir)])
        r_out = json.loads(rproc.stdout)
        self.assertEqual(r_out["count"], 1)
        self.assertTrue(Path(r_out["rendered"][0]["path"]).is_file())

        # Manifest SHA-256 integrity
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("overview.md", manifest["files"])
        self.assertIn("formulas.md", manifest["files"])
        for fname, rec in manifest["files"].items():
            self.assertEqual(rec["sha256"], hashlib.sha256((out / fname).read_bytes()).hexdigest())

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_gridded_table_cells_and_source_lines(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "grid.pdf"
        with fitz.open() as src:
            page = src.new_page()
            for x in (50, 150, 250):
                page.draw_line((x, 70), (x, 150))
            for y in (70, 110, 150):
                page.draw_line((50, y), (250, y))
            for x, y, text in ((62, 94, "A"), (163, 94, "B"), (62, 134, "C"), (163, 134, "D")):
                page.insert_text((x, y), text)
            src.save(str(pdf))
        out = self.base / "grid_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tables), 1)
        cells = tables[0]["cell_objects"]
        self.assertEqual([c["value"] for c in cells], ["A", "B", "C", "D"])
        self.assertTrue(all(c["source_line_ids"] for c in cells))

    def test_cross_column_block_splitting_and_three_column_order(self) -> None:
        # Three-column layout test
        blocks = [
            {"id": "Title", "type": "text", "bbox": [40, 20, 560, 45], "text": "Wide Title", "lines": [{"id": "t1", "bbox": [40, 20, 560, 45], "text": "Wide Title"}]},
            {"id": "C1_1", "type": "text", "bbox": [40, 70, 180, 120], "text": "c1a", "lines": [{"id": "l1", "bbox": [40, 70, 180, 90], "text": "c1a"}, {"id": "l2", "bbox": [40, 95, 180, 120], "text": "c1b"}]},
            {"id": "C1_2", "type": "text", "bbox": [40, 180, 180, 230], "text": "c1c", "lines": [{"id": "l3", "bbox": [40, 180, 180, 205], "text": "c1c"}, {"id": "l4", "bbox": [40, 205, 180, 230], "text": "c1d"}]},
            {"id": "C2_1", "type": "text", "bbox": [220, 70, 360, 120], "text": "c2a", "lines": [{"id": "l5", "bbox": [220, 70, 360, 90], "text": "c2a"}, {"id": "l6", "bbox": [220, 95, 360, 120], "text": "c2b"}]},
            {"id": "C2_2", "type": "text", "bbox": [220, 180, 360, 230], "text": "c2c", "lines": [{"id": "l7", "bbox": [220, 180, 360, 205], "text": "c2c"}, {"id": "l8", "bbox": [220, 205, 360, 230], "text": "c2d"}]},
            {"id": "C3_1", "type": "text", "bbox": [400, 70, 550, 120], "text": "c3a", "lines": [{"id": "l9", "bbox": [400, 70, 550, 90], "text": "c3a"}, {"id": "l10", "bbox": [400, 95, 550, 120], "text": "c3b"}]},
            {"id": "C3_2", "type": "text", "bbox": [400, 180, 550, 230], "text": "c3c", "lines": [{"id": "l11", "bbox": [400, 180, 550, 205], "text": "c3c"}, {"id": "l12", "bbox": [400, 205, 550, 230], "text": "c3d"}]},
        ]
        page = {"page": 1, "width": 600.0, "height": 800.0, "blocks": blocks}
        gutters = layout_engine.detect_column_gutters(blocks, 600.0, 800.0)
        self.assertEqual(len(gutters), 2)
        ordered = layout_engine.order_page_blocks(page, gutters)
        self.assertEqual([b["id"] for b in ordered], ["Title", "C1_1", "C1_2", "C2_1", "C2_2", "C3_1", "C3_2"])

    def test_symbol_font_decoding_without_mutating_raw(self) -> None:
        line = {
            "id": "L1",
            "text": "a + b = m",
            "bbox": [50, 100, 150, 112],
            "spans": [
                {"text": "a", "font": "SymbolMT", "size": 10.0, "origin": [50, 110], "bbox": [50, 100, 58, 112], "flags": 0},
                {"text": " + ", "font": "Helvetica", "size": 10.0, "origin": [58, 110], "bbox": [58, 100, 70, 112], "flags": 0},
                {"text": "b", "font": "Symbol", "size": 10.0, "origin": [70, 110], "bbox": [70, 100, 78, 112], "flags": 0},
                {"text": " = ", "font": "Helvetica", "size": 10.0, "origin": [78, 110], "bbox": [78, 100, 90, 112], "flags": 0},
                {"text": "m", "font": "ABC+Symbol", "size": 10.0, "origin": [90, 110], "bbox": [90, 100, 98, 112], "flags": 0},
            ],
        }
        info = formula_engine.format_line_rich_text(line)
        self.assertEqual(info["glyph_risk"], "symbol_font_decoded")
        self.assertIn("α", info["rich_text"])
        self.assertIn("β", info["rich_text"])
        self.assertIn("μ", info["rich_text"])
        self.assertEqual(line["text"], "a + b = m")

    def test_scan_classifier_and_preprocessing_and_ocr_audit(self) -> None:
        # 1. Scanned page classification
        scanned_page = {"page": 1, "width": 600.0, "height": 800.0, "character_count": 0, "blocks": [], "images": [{"bbox": [10, 10, 590, 790]}]}
        q1 = ocr_engine.classify_page_quality(scanned_page)
        self.assertEqual(q1["page_type"], "scanned_no_text")
        self.assertTrue(q1["ocr_recommended"])

        # 2. Garbled CMap / PUA classification
        garbled_page = {
            "page": 2,
            "width": 600.0,
            "height": 800.0,
            "character_count": 60,
            "images": [],
            "blocks": [{"type": "text", "lines": [{"text": "(cid:12)(cid:34)(cid:56)\ufffd\ufffd\ufffd broken font text"}]}],
        }
        q2 = ocr_engine.classify_page_quality(garbled_page)
        self.assertEqual(q2["page_type"], "garbled_font_encoding")
        self.assertTrue(q2["ocr_recommended"])

        # 3. OCR suspicious token audit & dual-layer diff
        ocr_blocks = [{
            "id": "p0001_ocr_b001",
            "text": "Accuracy O.5 and l00 samples",
            "lines": [{
                "id": "p0001_ocr_b001_l01",
                "spans": [
                    {"text": "Accuracy", "confidence": 94.0, "bbox": [10, 10, 50, 20]},
                    {"text": "O.5", "confidence": 48.0, "bbox": [55, 10, 75, 20]},
                    {"text": "100", "confidence": 92.0, "bbox": [80, 10, 100, 20]},
                ],
            }],
        }]
        audit = ocr_engine.audit_ocr_blocks(ocr_blocks, 1)
        self.assertEqual(audit["suspicious_token_count"], 1)
        self.assertIn("digit_letter_confusion", audit["suspicious_tokens"][0]["reasons"])

        diff = ocr_engine.compute_dual_layer_diff([{"text": "Measurement 18 samples"}], [{"text": "Measurement 16 samples"}])
        self.assertIsNotNone(diff)
        self.assertIn("18", diff["native_only_sample"])
        self.assertIn("16", diff["ocr_only_sample"])

        # 4. Real Pillow/NumPy scan deskew + Otsu preprocessing when Pillow is installed
        try:
            from PIL import Image, ImageDraw  # type: ignore
        except ImportError:
            return
        img = Image.new("L", (400, 240), color=235)
        draw = ImageDraw.Draw(img)
        for y in range(40, 200, 24):
            draw.rectangle([40, y, 360, y + 6], fill=30)
        skewed = img.rotate(-2.5, fillcolor=235)
        raw_png = self.base / "skewed_scan.png"
        skewed.save(raw_png)
        out_png, meta = ocr_engine.preprocess_scan_image(raw_png, self.base / "pre")
        self.assertTrue(out_png.is_file())
        self.assertTrue(meta["applied"])
        self.assertIn("otsu_binarize", " ".join(meta["steps"]))

    def test_find_evidence_typography_hyphen_conflicts_and_multi_pdf(self) -> None:
        sha1 = hashlib.sha256(self.simple_pdf.read_bytes()).hexdigest()
        doc1_path = self.base / "doc1.json"
        doc2_path = self.base / "doc2.json"
        doc1 = {
            "source": {"file_name": "paper_a.pdf", "sha256": sha1},
            "pages": [
                {
                    "page": 1,
                    "reading_order": ["b1", "b2"],
                    "blocks": [
                        {"id": "b1", "type": "text", "source": "pdf_text_layer", "lines": [{"id": "l1", "bbox": [1, 2, 3, 4], "text": "The e\ufb03ciency in m\u00b2 and trans-"}]},
                        {"id": "b2", "type": "text", "source": "pdf_text_layer", "lines": [{"id": "l2", "bbox": [1, 5, 3, 7], "text": "port\u00adation rate."}]},
                    ],
                },
                {
                    "page": 2,
                    "blocks": [{"id": "o1", "type": "text", "source": "tesseract_ocr", "lines": [{"id": "ol1", "bbox": [1, 2, 3, 4], "text": "Measurement 16"}]}],
                    "original_text_blocks_preserved": [{"id": "n1", "type": "text", "source": "pdf_text_layer", "lines": [{"id": "nl1", "bbox": [1, 2, 3, 4], "text": "Measurement 18"}]}],
                },
            ],
        }
        doc2 = {
            "source": {"file_name": "paper_b.pdf", "sha256": "b" * 64},
            "pages": [{"page": 1, "blocks": [{"id": "b9", "type": "text", "source": "pdf_text_layer", "lines": [{"id": "l9", "bbox": [1, 2, 3, 4], "text": "beta control group"}]}]}],
        }
        doc1_path.write_text(json.dumps(doc1), encoding="utf-8")
        doc2_path.write_text(json.dumps(doc2), encoding="utf-8")

        # Ligature & hyphenation in typography mode (without folding m² -> m2)
        p_lit = self.run_cli(EVIDENCE_CLI, ["--document", str(doc1_path), "--quote", "efficiency"])
        self.assertEqual(json.loads(p_lit.stdout)["match_count"], 0)
        p_typ = self.run_cli(EVIDENCE_CLI, ["--document", str(doc1_path), "--quote", "efficiency", "--match-mode", "typography", "--source-pdf", str(self.simple_pdf)])
        res_typ = json.loads(p_typ.stdout)
        self.assertTrue(res_typ["source_pdf_verified"])
        self.assertEqual(res_typ["match_count"], 1)
        self.assertIn("\ufb03", res_typ["matches"][0]["lines"][0]["text"])

        p_exp = self.run_cli(EVIDENCE_CLI, ["--document", str(doc1_path), "--quote", "m2", "--match-mode", "typography"])
        self.assertEqual(json.loads(p_exp.stdout)["match_count"], 0)

        p_hyp = self.run_cli(EVIDENCE_CLI, ["--document", str(doc1_path), "--quote", "transportation", "--match-mode", "typography"])
        self.assertEqual(json.loads(p_hyp.stdout)["match_count"], 1)

        # Dual-layer conflict
        p_conf = self.run_cli(EVIDENCE_CLI, ["--document", str(doc1_path), "--quote", "Measurement 18", "--text-layer", "both"])
        res_conf = json.loads(p_conf.stdout)
        self.assertEqual(res_conf["matches"][0]["text_layer"], "original")
        self.assertEqual(res_conf["layer_conflicts"][0]["absent_from"], ["ocr"])

        # Multi-PDF distinct provenance
        p_multi = self.run_cli(EVIDENCE_CLI, ["--document", str(doc1_path), "--document", str(doc2_path), "--quote", "beta control"])
        res_multi = json.loads(p_multi.stdout)
        self.assertEqual(res_multi["match_count"], 1)
        self.assertEqual(res_multi["matches"][0]["source_file"], "paper_b.pdf")

        # Tampered source PDF rejected
        self.simple_pdf.write_bytes(b"corrupted")
        self.run_cli(EVIDENCE_CLI, ["--document", str(doc1_path), "--quote", "Measurement", "--source-pdf", str(self.simple_pdf)], expected=2)

    def test_validate_result_init_check_anchors_and_contract(self) -> None:
        case_path = self.base / "case.json"
        out_dir = self.base / "out"
        case_path.write_text(json.dumps({
            "case_id": "doc-v2-01",
            "output_contract": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": ["success", "partial", "unreadable"]},
                    "answer": {"type": "string"},
                    "note": {"type": ["string", "null"]},
                },
                "required": ["status", "answer"],
            },
        }), encoding="utf-8")

        p_init = self.run_cli(VALIDATE_CLI, ["init", "--case", str(case_path), "--input", str(self.base), "--output", str(out_dir)])
        init_res = json.loads(p_init.stdout)
        self.assertEqual(init_res["pdf_count"], 1)
        self.assertEqual(init_res["result_checkpoint"], "created_partial")
        checkpoint = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(checkpoint["status"], "partial")

        doc_path = self.base / "doc.json"
        doc_path.write_text(json.dumps({
            "source": {"file_name": "demo.pdf", "sha256": hashlib.sha256(self.simple_pdf.read_bytes()).hexdigest()},
            "pages": [{"page": 1, "blocks": [{"id": "p0001_b001", "lines": [{"id": "p0001_b001_l01"}]}]}],
            "tables": ["p0001_t01"],
        }), encoding="utf-8")

        # Valid check with real anchor
        checkpoint["sources"] = [{"pdf": "demo.pdf", "page": 1, "block_id": "p0001_b001", "table_id": "p0001_t01"}]
        (out_dir / "result.json").write_text(json.dumps(checkpoint), encoding="utf-8")
        p_ok = self.run_cli(VALIDATE_CLI, [
            "check", "--harness-contract", "--case", str(case_path),
            "--result", str(out_dir / "result.json"), "--output-dir", str(out_dir),
            "--document", str(doc_path), "--source-pdf", str(self.simple_pdf),
        ])
        ok_rep = json.loads(p_ok.stdout)
        self.assertTrue(ok_rep["valid"])
        self.assertEqual(ok_rep["checked_anchor_count"], 2)
        self.assertEqual(ok_rep["warnings"], [])

        # Hallucinated block_id produces warning; invalid page produces error
        checkpoint["sources"] = [{"pdf": "demo.pdf", "page": 9, "block_id": "p0001_b999"}]
        (out_dir / "result.json").write_text(json.dumps(checkpoint), encoding="utf-8")
        p_bad = self.run_cli(VALIDATE_CLI, [
            "check", "--harness-contract", "--case", str(case_path),
            "--result", str(out_dir / "result.json"), "--output-dir", str(out_dir),
            "--document", str(doc_path),
        ], expected=1)
        bad_rep = json.loads(p_bad.stdout)
        self.assertFalse(bad_rep["valid"])
        self.assertTrue(any("outside parsed document pages" in e for e in bad_rep["errors"]))
        self.assertTrue(any("p0001_b999" in w for w in bad_rep["warnings"]))

    def test_error_paths_and_output_isolation(self) -> None:
        out = self.base / "nonempty"
        out.mkdir()
        sentinel = out / "keep.txt"
        sentinel.write_text("safe", encoding="utf-8")
        self.run_cli(PARSE_CLI, ["--input", str(self.simple_pdf), "--output", str(out), "--ocr", "never"], expected=2)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "safe")
        self.run_cli(PARSE_CLI, ["--input", str(self.base / "missing.pdf"), "--output", str(self.base / "o2")], expected=2)
        self.run_cli(PARSE_CLI, ["--input", str(self.simple_pdf), "--output", str(self.base / "o3"), "--first-page", "0"], expected=2)
        self.run_cli(PARSE_CLI, ["--input", str(self.simple_pdf), "--output", str(self.base / "o4"), "--dpi", "30"], expected=2)

    def test_table_null_vs_empty_and_fallback_disagreement(self) -> None:
        md = table_engine.tables_markdown([{
            "id": "p0001_t01", "page": 1, "rows": [["x", None], ["", "0"]], "bbox": [0, 0, 10, 10],
            "engine": "synthetic", "row_count": 2, "column_count": 2, "verification": "unverified",
        }])
        self.assertIn("<null>", md)
        self.assertNotIn("None", md)

        primary = [{"page": 1, "id": "p0001_t01", "bbox": [0, 0, 100, 100], "rows": [["A", "1"]], "column_count": 2, "row_count": 1, "engine": "e1"}]
        fallback = [
            {"page": 1, "id": "p0001_t01", "bbox": [0, 0, 100, 100], "rows": [["B", "1"]], "column_count": 2, "row_count": 1, "engine": "e2"},
            {"page": 1, "id": "p0001_t02", "bbox": [0, 200, 100, 300], "rows": [["C", "2"]], "column_count": 2, "row_count": 1, "engine": "e2"},
        ]
        rec = table_engine.reconcile_tables(primary, fallback)
        self.assertEqual([t["id"] for t in rec], ["p0001_t01", "p0001_t02"])
        self.assertEqual(rec[0]["fallback_review_candidate"]["rows"], [["B", "1"]])

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_encrypted_pdf_returns_exit_code_4(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        enc_pdf = self.base / "locked.pdf"
        with fitz.open() as src:
            pg = src.new_page()
            pg.insert_text((50, 100), "Secret content")
            src.save(str(enc_pdf), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret123", owner_pw="owner123")
        proc = self.run_cli(PARSE_CLI, ["--input", str(enc_pdf), "--output", str(self.base / "enc_out")], expected=4)
        self.assertIn("encrypted", proc.stderr.lower())

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_borderless_caption_table_and_rowspan_candidate(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "borderless.pdf"
        with fitz.open() as src:
            pg = src.new_page(width=595, height=842)
            pg.insert_text((50, 80), "Table 2. Rule-less grouped parameter ablation.", fontsize=10)
            rows = [
                ("Group", "Variant", "F1"),
                ("Encoder", "Small", "84.1"),
                ("", "Large", "88.7"),
                ("Decoder", "Base", "86.3"),
            ]
            y = 110
            for g, v, f1 in rows:
                if g:
                    pg.insert_text((55, y), g, fontsize=9.5)
                pg.insert_text((195, y), v, fontsize=9.5)
                pg.insert_text((345, y), f1, fontsize=9.5)
                y += 18
            src.save(str(pdf))
        out = self.base / "borderless_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["engine"], "borderless_spatial_fallback")
        self.assertEqual(tables[0]["column_count"], 3)
        # Row 3 col 1 is raw null with rowspan_candidate pointing to "Encoder"
        r3c1 = next(c for c in tables[0]["cell_objects"] if c["row"] == 3 and c["column"] == 1)
        self.assertIsNone(r3c1["value"])
        self.assertTrue(r3c1.get("rowspan_candidate"))
        self.assertEqual(r3c1.get("interpreted_group_value"), "Encoder")

    def test_chinese_headings_and_roman_appendix_hierarchy(self) -> None:
        pages = [{
            "page": 1,
            "width": 595.0,
            "height": 842.0,
            "blocks": [
                {"id": "b1", "type": "text", "bbox": [50, 100, 260, 118], "text": "一、研究背景", "font_size": 12.0, "bold_fraction_based": True, "lines": [{"id": "l1", "bbox": [50, 100, 260, 118], "text": "一、研究背景"}]},
                {"id": "b2", "type": "text", "bbox": [50, 135, 260, 152], "text": "（一）实验材料", "font_size": 10.5, "bold_fraction_based": True, "lines": [{"id": "l2", "bbox": [50, 135, 260, 152], "text": "（一）实验材料"}]},
                {"id": "b3", "type": "text", "bbox": [50, 180, 260, 198], "text": "I. INTRODUCTION", "font_size": 11.0, "bold_fraction_based": True, "lines": [{"id": "l3", "bbox": [50, 180, 260, 198], "text": "I. INTRODUCTION"}]},
                {"id": "b4", "type": "text", "bbox": [50, 220, 260, 238], "text": "Appendix A: Proofs", "font_size": 11.0, "bold_fraction_based": True, "lines": [{"id": "l4", "bbox": [50, 220, 260, 238], "text": "Appendix A: Proofs"}]},
                {"id": "b5", "type": "text", "bbox": [50, 260, 260, 276], "text": "10 mg/mL solution", "font_size": 9.5, "bold_fraction_based": False, "lines": [{"id": "l5", "bbox": [50, 260, 260, 276], "text": "10 mg/mL solution"}]},
            ],
            "reading_order": ["b1", "b2", "b3", "b4", "b5"],
        }]
        import structure_engine
        structure_engine.classify_captions_and_headings(pages, body_size=9.5)
        self.assertEqual(pages[0]["blocks"][0]["role"], "heading")
        self.assertEqual(pages[0]["blocks"][0]["heading_level"], 1)
        self.assertEqual(pages[0]["blocks"][1]["role"], "heading")
        self.assertEqual(pages[0]["blocks"][1]["heading_level"], 2)
        self.assertEqual(pages[0]["blocks"][2]["role"], "heading")
        self.assertEqual(pages[0]["blocks"][3]["role"], "heading")
        # Measurement must NOT be misclassified as a numbered heading
        self.assertNotEqual(pages[0]["blocks"][4].get("role"), "heading")

    def test_validate_result_multi_pdf_parsed_dir_scoping(self) -> None:
        out_dir = self.base / "multi_out"
        parsed = out_dir / "parsed"
        (parsed / "a").mkdir(parents=True)
        (parsed / "b").mkdir(parents=True)
        sha_a = hashlib.sha256(self.simple_pdf.read_bytes()).hexdigest()
        pdf_b = self.base / "demo_b.pdf"
        pdf_b.write_bytes(self.simple_pdf.read_bytes() + b"\n%b")
        sha_b = hashlib.sha256(pdf_b.read_bytes()).hexdigest()
        (parsed / "a" / "document.json").write_text(json.dumps({
            "source": {"file_name": "demo.pdf", "sha256": sha_a},
            "pages": [{"page": 1, "blocks": [{"id": "p0001_b001", "lines": []}]}],
        }), encoding="utf-8")
        (parsed / "b" / "document.json").write_text(json.dumps({
            "source": {"file_name": "demo_b.pdf", "sha256": sha_b},
            "pages": [{"page": 1, "blocks": []}, {"page": 2, "blocks": [{"id": "p0002_b001", "lines": []}]}],
        }), encoding="utf-8")
        case_path = self.base / "case_multi.json"
        case_path.write_text(json.dumps({"case_id": "multi-01", "output_contract": {"properties": {"status": {"type": "string"}}, "required": ["status"]}}), encoding="utf-8")
        res_path = out_dir / "result.json"
        # Page 2 on demo.pdf (which only has 1 page!) must FAIL per-document scoping even though demo_b.pdf has 2 pages!
        res_path.write_text(json.dumps({
            "case_id": "multi-01",
            "status": "success",
            "sources": [{"pdf": "demo.pdf", "page": 2}],
        }), encoding="utf-8")
        proc = self.run_cli(VALIDATE_CLI, [
            "check", "--harness-contract", "--case", str(case_path), "--result", str(res_path),
            "--output-dir", str(out_dir), "--parsed-dir", str(parsed),
            "--source-pdf", str(self.simple_pdf), "--source-pdf", str(pdf_b),
        ], expected=1)
        self.assertIn("outside parsed document pages", proc.stdout)

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_rotated_90deg_page_table_coords_and_crop(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "rot_table.pdf"
        with fitz.open() as src:
            pg = src.new_page(width=595, height=842)
            for x in (50, 150, 250):
                pg.draw_line((x, 70), (x, 150))
            for y in (70, 110, 150):
                pg.draw_line((50, y), (250, y))
            for x, y, txt in ((65, 95, "H1"), (165, 95, "H2"), (65, 135, "V1"), (165, 135, "V2")):
                pg.insert_text((x, y), txt, fontsize=10)
            pg.set_rotation(90)
            src.save(str(pdf))
        out = self.base / "rot_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tables), 1)
        t = tables[0]
        pw, ph = doc["pages"][0]["width"], doc["pages"][0]["height"]
        # Displayed page is 842x595; table bbox must NOT be double-rotated outside [0..pw, 0..ph]
        self.assertGreaterEqual(t["bbox"][0], 0.0)
        self.assertLessEqual(t["bbox"][2], pw + 1.0)
        self.assertGreaterEqual(t["bbox"][1], 0.0)
        self.assertLessEqual(t["bbox"][3], ph + 1.0)
        self.assertTrue(t["source_line_ids"])
        # Render crop on rotated page must succeed and contain actual ink
        crop_dir = self.base / "rot_crops"
        rproc = self.run_cli(RENDER_CLI, ["--pdf", str(pdf), "--parsed-dir", str(out), "--target", t["id"], "--output", str(crop_dir)])
        crop_path = Path(json.loads(rproc.stdout)["rendered"][0]["path"])
        self.assertTrue(crop_path.is_file())
        try:
            from PIL import Image  # type: ignore
            im = Image.open(crop_path).convert("L")
            self.assertLess(im.getextrema()[0], 200)  # real dark table ink present!
        except ImportError:
            pass

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_large_vector_scatter_plot_linear_speed(self) -> None:
        import time
        import structure_engine
        fitz = pdf_utils.import_pymupdf()
        with fitz.open() as src:
            pg = src.new_page(width=595, height=842)
            for i in range(5000):
                x = 80 + (i * 37) % 400
                y = 100 + (i * 53) % 250
                pg.draw_rect(fitz.Rect(x, y, x + 4, y + 4))
            t0 = time.perf_counter()
            regions = structure_engine.extract_vector_figure_regions(pg, fitz, pg.rotation_matrix, 1, 595, 842, [])
            dt = time.perf_counter() - t0
        self.assertEqual(len(regions), 1)
        self.assertLess(dt, 1.5, f"Vector clustering too slow: {dt:.3f}s")

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_algorithm_box_not_table_and_titleless_section1(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "alg_memo.pdf"
        with fitz.open() as src:
            pg = src.new_page(width=595, height=842)
            pg.draw_line((45, 80), (520, 80), width=1.2)
            pg.insert_text((50, 96), "Algorithm 1: Iterative Layout Refinement", fontsize=9.5)
            pg.draw_line((45, 102), (520, 102), width=0.8)
            pg.insert_text((50, 118), "1: Input: document D", fontsize=9)
            pg.insert_text((360, 118), "// O(N)", fontsize=9)
            pg.insert_text((50, 134), "2: return ordered blocks", fontsize=9)
            pg.insert_text((360, 134), "// done", fontsize=9)
            pg.draw_line((45, 144), (520, 144), width=1.2)
            pg.insert_text((45, 200), "1. Introduction", fontsize=12)
            pg.insert_text((45, 220), "This memo begins directly with a numbered heading.", fontsize=9.5)
            src.save(str(pdf))
        out = self.base / "alg_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
        sections = json.loads((out / "sections.json").read_text(encoding="utf-8"))
        self.assertEqual(tables, [])
        self.assertIsNone(doc["paper_metadata"]["title"])
        self.assertTrue(any("1. Introduction" in s["title"] for s in sections))

    def test_cjk_line_wrap_evidence_lookup(self) -> None:
        cjk_doc = {
            "source": {"file_name": "cn_paper.pdf", "sha256": "c" * 64},
            "pages": [{
                "page": 1,
                "reading_order": ["b1"],
                "blocks": [{
                    "id": "b1", "type": "text", "source": "pdf_text_layer",
                    "lines": [
                        {"id": "l1", "bbox": [40, 100, 260, 114], "text": "本文提出一种面向多栏科研文献的深度学"},
                        {"id": "l2", "bbox": [40, 118, 260, 132], "text": "习解析框架，显著提升三线表还原精度。"},
                    ],
                }],
            }],
        }
        p = self.base / "cjk.json"
        p.write_text(json.dumps(cjk_doc, ensure_ascii=False), encoding="utf-8")
        proc = self.run_cli(EVIDENCE_CLI, ["--document", str(p), "--quote", "深度学习解析框架", "--match-mode", "typography"])
        res = json.loads(proc.stdout)
        self.assertEqual(res["match_count"], 1)
        self.assertEqual([ln["line_id"] for ln in res["matches"][0]["lines"]], ["l1", "l2"])

    def test_leading_heading_split_in_merged_block(self) -> None:
        import structure_engine
        pages = [{
            "page": 1, "width": 595.0, "height": 842.0,
            "blocks": [{
                "id": "p0001_b001", "type": "text", "bbox": [45, 120, 260, 160],
                "text": "1. Introduction\nLeft column body text continues cleanly here.",
                "lines": [
                    {"id": "p0001_b001_l01", "bbox": [45, 120, 160, 134], "text": "1. Introduction", "spans": []},
                    {"id": "p0001_b001_l02", "bbox": [45, 140, 260, 160], "text": "Left column body text continues cleanly here.", "spans": []},
                ],
            }],
            "reading_order": [],
        }]
        structure_engine.classify_captions_and_headings(pages, body_size=None)
        roles = [(b["id"], b.get("role")) for b in pages[0]["blocks"]]
        self.assertEqual(roles, [("p0001_b001_h", "heading"), ("p0001_b001", None)])

    def test_validate_result_enum_type_and_plural_pages(self) -> None:
        case_p = self.base / "case_enum.json"
        res_p = self.base / "res_enum.json"
        doc_p = self.base / "doc_enum.json"
        case_p.write_text(json.dumps({
            "case_id": "enum-01",
            "output_contract": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": ["success", "partial", "unreadable"]},
                    "sources": {"type": "array"},
                },
                "required": ["status", "sources"],
            },
        }), encoding="utf-8")
        doc_p.write_text(json.dumps({"source": {"file_name": "a.pdf", "sha256": "a" * 64}, "pages": [{"page": 1, "blocks": []}]}), encoding="utf-8")
        res_p.write_text(json.dumps({
            "case_id": "enum-01",
            "status": "BOGUS",
            "sources": "not_an_array",
            "uncertainty": [{"item": "x", "pages": [1, 99]}],
        }), encoding="utf-8")
        proc = self.run_cli(VALIDATE_CLI, [
            "check", "--harness-contract", "--case", str(case_p), "--result", str(res_p),
            "--output-dir", str(self.base), "--document", str(doc_p),
        ], expected=1)
        rep = json.loads(proc.stdout)
        err_blob = "\n".join(rep["errors"])
        self.assertIn("not in allowed enum", err_blob)
        self.assertIn("invalid type", err_blob)
        self.assertIn("PDF page 99 is outside", err_blob)

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_page2_header_and_divider_rules_never_swallow_2col_body(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "page2_rules.pdf"
        with fitz.open() as src:
            p = src.new_page(width=595, height=842)
            p.insert_text((45, 42), "IEEE Transactions on Pattern Analysis (2025)", fontsize=8)
            p.draw_line((45, 52), (550, 52), width=0.8)  # Running header rule
            p.insert_text((45, 90), "3. Methodology", fontsize=11)
            p.insert_text((45, 110), "Left column body paragraph one explains", fontsize=9.5)
            p.insert_text((45, 124), "our experimental methodology in detail.", fontsize=9.5)
            p.insert_text((45, 150), "Left column paragraph two reports key", fontsize=9.5)
            p.insert_text((45, 164), "hyperparameters for fair evaluation.", fontsize=9.5)
            p.insert_text((315, 90), "Right column body continues seamlessly", fontsize=9.5)
            p.insert_text((315, 104), "with ablation comparisons across tasks.", fontsize=9.5)
            p.insert_text((315, 130), "4. Discussion", fontsize=11)
            p.insert_text((315, 150), "Our findings confirm strong robustness.", fontsize=9.5)
            p.draw_line((45, 420), (550, 420), width=0.8)  # Divider rule
            src.save(str(pdf))
        out = self.base / "p2_rules_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        sections = json.loads((out / "sections.json").read_text(encoding="utf-8"))
        doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
        doc_md = (out / "document.md").read_text(encoding="utf-8")
        self.assertEqual(tables, [])
        self.assertEqual([s["title"] for s in sections], ["3. Methodology", "4. Discussion"])
        self.assertEqual(doc["pages"][0]["column_count_detected"], 2)
        self.assertIn("our experimental methodology in detail.", doc_md)
        self.assertIn("Our findings confirm strong robustness.", doc_md)

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_header_rule_above_real_booktabs_table_does_not_merge_body(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "header_plus_table.pdf"
        with fitz.open() as src:
            p = src.new_page(width=595, height=842)
            p.draw_line((45, 52), (550, 52), width=0.8)  # Header rule
            p.draw_line((45, 120), (550, 120), width=0.8)  # Unrelated divider rule >100pt above table
            p.insert_text((45, 155), "1. Results", fontsize=11)
            p.insert_text((45, 175), "We present quantitative results in Table 3 below.", fontsize=9.5)
            p.insert_text((45, 296), "Table 3. Real metrics.", fontsize=9.5)
            p.draw_line((45, 310), (550, 310), width=1.2)
            for x, v in zip((55, 240, 400), ("Method", "Acc", "Time")):
                p.insert_text((x, 326), v, fontsize=9)
            p.draw_line((45, 334), (550, 334), width=0.8)
            for x, v in zip((55, 240, 400), ("Model A", "91.2", "12 ms")):
                p.insert_text((x, 352), v, fontsize=9)
            for x, v in zip((55, 240, 400), ("Model B", "94.5", "10 ms")):
                p.insert_text((x, 370), v, fontsize=9)
            p.draw_line((45, 380), (550, 380), width=1.2)
            src.save(str(pdf))
        out = self.base / "hdr_tbl_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        sections = json.loads((out / "sections.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tables), 1)
        self.assertGreaterEqual(tables[0]["bbox"][1], 305.0)
        self.assertEqual(tables[0]["row_count"], 3)
        self.assertEqual(tables[0]["column_count"], 3)
        self.assertTrue(any("1. Results" in s["title"] for s in sections))

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_mixed_style_word_and_small_caps_zero_corruption(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "verbatim_style.pdf"
        with fitz.open() as src:
            p = src.new_page(width=595, height=842)
            p.insert_text((50, 100), "METHOD", fontsize=10)
            p.insert_text((93, 100), "OLOGY", fontsize=7.0)  # same baseline small caps
            p.insert_text((50, 130), "ef", fontsize=10, fontname="hebo")
            p.insert_text((60.0, 130), "fect", fontsize=10, fontname="helv")  # style change mid-word
            src.save(str(pdf))
        out = self.base / "style_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        md = (out / "document.md").read_text(encoding="utf-8")
        self.assertIn("METHODOLOGY", md)
        self.assertNotIn("_{OLOGY}", md)
        self.assertIn("effect", md)
        self.assertNotIn("ef fect", md)

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_bottom_reference_with_doi_not_excluded_as_footer(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "dense_ref.pdf"
        with fitz.open() as src:
            p = src.new_page(width=595, height=842)
            p.insert_text((45, 80), "References", fontsize=11)
            p.insert_text((45, 110), "[1] A. Alpha. First paper. Nature, 2023.", fontsize=9)
            # Dense conference page reference sitting in bottom 5.5% containing IEEE + Vol. + DOI
            p.insert_text((45, 798), "[9] B. Beta. Deep Parsing. IEEE Transactions, Vol. 12, DOI: 10.1000/xyz", fontsize=8.5)
            src.save(str(pdf))
        out = self.base / "dense_ref_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        refs = json.loads((out / "references.json").read_text(encoding="utf-8"))
        self.assertEqual(len(refs), 2)
        self.assertIn("10.1000/xyz", refs[1]["text"])

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_render_inspect_flagged_only_empty_degenerate_bbox_and_figure_target(self) -> None:
        out = self.base / "clean_parsed"
        self.run_cli(PARSE_CLI, ["--input", str(self.simple_pdf), "--output", str(out), "--ocr", "never", "--no-tables"])
        # --flagged-only on clean PDF with empty targets must succeed with exit 0 and count 0
        p_empty = self.run_cli(RENDER_CLI, ["--pdf", str(self.simple_pdf), "--parsed-dir", str(out), "--flagged-only", "--output", str(self.base / "crops_empty")], expected=0)
        res_empty = json.loads(p_empty.stdout)
        self.assertEqual(res_empty["status"], "ok")
        self.assertEqual(res_empty["count"], 0)
        # Degenerate out-of-page bbox must gracefully fall back to full page instead of crashing
        p_deg = self.run_cli(RENDER_CLI, ["--pdf", str(self.simple_pdf), "--page", "1", "--bbox", "9999,9999,10000,10000", "--output", str(self.base / "crops_deg")], expected=0)
        res_deg = json.loads(p_deg.stdout)
        self.assertEqual(res_deg["count"], 1)
        self.assertTrue(res_deg["rendered"][0]["fallback_full_page"])
        # Figure target lookup via figures.json
        complex_pdf = self.base / "fig_pdf.pdf"
        make_complex_scientific_pdf(complex_pdf)
        out_c = self.base / "fig_parsed"
        self.run_cli(PARSE_CLI, ["--input", str(complex_pdf), "--output", str(out_c), "--ocr", "never"])
        figs = json.loads((out_c / "figures.json").read_text(encoding="utf-8"))
        vfig = next(f for f in figs if f["kind"] == "vector_figure_region")
        p_fig = self.run_cli(RENDER_CLI, ["--pdf", str(complex_pdf), "--parsed-dir", str(out_c), "--target", f"figure:{vfig['id']}", "--output", str(self.base / "crops_fig")], expected=0)
        self.assertEqual(json.loads(p_fig.stdout)["count"], 1)

    def test_validate_result_formula_id_and_plural_anchor_lists(self) -> None:
        parsed = self.base / "parsed_anc"
        parsed.mkdir()
        (parsed / "document.json").write_text(json.dumps({
            "source": {"file_name": "demo.pdf", "sha256": hashlib.sha256(self.simple_pdf.read_bytes()).hexdigest()},
            "pages": [{"page": 1, "blocks": [{"id": "p0001_b001", "lines": [{"id": "p0001_b001_l01"}]}]}],
            "tables": ["p0001_t01"],
        }), encoding="utf-8")
        (parsed / "formulas.json").write_text(json.dumps([{"id": "p0001_b001_l01_formula", "page": 1}]), encoding="utf-8")
        case_p = self.base / "case_anc.json"
        case_p.write_text(json.dumps({"case_id": "anc-1", "output_contract": {"properties": {"status": {"type": "string"}}, "required": ["status"]}}), encoding="utf-8")
        res_p = self.base / "res_anc.json"
        # Valid plural + formula anchors -> 0 warnings
        res_p.write_text(json.dumps({
            "case_id": "anc-1", "status": "success",
            "sources": [{"page": 1, "block_ids": ["p0001_b001"], "source_line_ids": ["p0001_b001_l01"], "table_ids": ["p0001_t01"], "formula_id": "p0001_b001_l01_formula"}],
        }), encoding="utf-8")
        ok = json.loads(self.run_cli(VALIDATE_CLI, ["check", "--harness-contract", "--case", str(case_p), "--result", str(res_p), "--output-dir", str(self.base), "--parsed-dir", str(parsed)]).stdout)
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["checked_anchor_count"], 4)
        self.assertEqual(ok["warnings"], [])
        # Invalid formula_id & source_line_ids -> warnings emitted (still valid=True so non-blocking)
        res_p.write_text(json.dumps({
            "case_id": "anc-1", "status": "success",
            "sources": [{"page": 1, "source_line_ids": ["p0001_b001_l99"], "formula_id": "fake_eq"}],
        }), encoding="utf-8")
        warn_rep = json.loads(self.run_cli(VALIDATE_CLI, ["check", "--harness-contract", "--case", str(case_p), "--result", str(res_p), "--output-dir", str(self.base), "--parsed-dir", str(parsed)]).stdout)
        self.assertTrue(warn_rep["valid"])
        self.assertEqual(len(warn_rep["warnings"]), 2)

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_overhanging_col1_equation_does_not_chop_col2(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "overhang.pdf"
        with fitz.open() as src:
            p = src.new_page(width=595, height=842)
            # Left column x=45..265, gutter around x=290, right column x=315..545
            p.insert_text((45, 90), "1. Left Intro", fontsize=11)
            p.insert_text((45, 110), "Left paragraph before wide equation.", fontsize=9.5)
            # Overhanging equation in Col 1 extending to x=304 (crosses x=290 by 14pt, < span_margin!)
            p.insert_text((60, 145), "E_long = alpha + beta + gamma + delta + epsilon", fontsize=9.5)
            p.insert_text((45, 180), "Left paragraph after equation.", fontsize=9.5)
            p.insert_text((315, 90), "2. Right Top", fontsize=11)
            p.insert_text((315, 110), "Right top paragraph before gutter.", fontsize=9.5)
            p.insert_text((315, 180), "Right bottom paragraph stays in Col 2.", fontsize=9.5)
            src.save(str(pdf))
        out = self.base / "overhang_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
        p1 = doc["pages"][0]
        bmap = {b["id"]: b for b in p1["blocks"]}
        ordered = "\n".join(bmap[bid]["text"] for bid in p1["reading_order"])
        # All Left column items MUST precede ALL Right column items!
        self.assertLess(ordered.find("Left paragraph after equation."), ordered.find("2. Right Top"))
        self.assertLess(ordered.find("Right top paragraph"), ordered.find("Right bottom paragraph"))

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_shaded_header_and_zebra_row_table_extraction(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "shaded_table.pdf"
        with fitz.open() as src:
            p = src.new_page(width=595, height=842)
            p.insert_text((45, 75), "Table 4. Shaded Nature-style benchmark.", fontsize=9.5)
            # Shaded header band (no thin rules!)
            p.draw_rect(fitz.Rect(45, 88, 540, 108), fill=(0.88, 0.90, 0.94), width=0)
            for x, lbl in ((52, "Method"), (250, "Precision"), (410, "Recall")):
                p.insert_text((x, 102), lbl, fontsize=9)
            p.insert_text((52, 124), "Baseline", fontsize=9)
            p.insert_text((250, 124), "82.1%", fontsize=9)
            p.insert_text((410, 124), "79.4%", fontsize=9)
            # Zebra shaded second row
            p.draw_rect(fitz.Rect(45, 134, 540, 154), fill=(0.94, 0.94, 0.94), width=0)
            p.insert_text((52, 148), "Ours v2.2", fontsize=9)
            p.insert_text((250, 148), "95.3%", fontsize=9)
            p.insert_text((410, 148), "94.0%", fontsize=9)
            src.save(str(pdf))
        out = self.base / "shaded_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["column_count"], 3)
        self.assertGreaterEqual(tables[0]["row_count"], 3)
        blob = json.dumps(tables[0]["rows"])
        self.assertIn("Ours v2.2", blob)
        self.assertIn("95.3%", blob)

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_wrapped_multiline_cell_merged_in_booktabs_body(self) -> None:
        fitz = pdf_utils.import_pymupdf()
        pdf = self.base / "wrapped_cell.pdf"
        with fitz.open() as src:
            p = src.new_page(width=595, height=842)
            p.insert_text((45, 80), "Table 5. Wrapped model description.", fontsize=9.5)
            p.draw_line((45, 92), (540, 92), width=1.2)
            for x, lbl in ((52, "Model"), (270, "Score"), (410, "Speed")):
                p.insert_text((x, 108), lbl, fontsize=9)
            p.draw_line((45, 114), (540, 114), width=0.8)
            # Row 1: tight 2-line wrapped cell in col 1 (y=130 & y=142; gap ~ 2pt)
            p.insert_text((52, 130), "Hierarchical", fontsize=9)
            p.insert_text((270, 130), "93.8", fontsize=9)
            p.insert_text((410, 130), "14.2 ms", fontsize=9)
            p.insert_text((52, 142), "Transformer", fontsize=9)
            # Row 2: normal row well below (y=166)
            p.insert_text((52, 166), "Linear Model", fontsize=9)
            p.insert_text((270, 166), "85.1", fontsize=9)
            p.insert_text((410, 166), "5.0 ms", fontsize=9)
            p.draw_line((45, 176), (540, 176), width=1.2)
            src.save(str(pdf))
        out = self.base / "wrapped_out"
        self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        tables = json.loads((out / "tables.json").read_text(encoding="utf-8"))
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["row_count"], 3)  # 1 header + 2 body rows (no orphan row!)
        self.assertIn("Hierarchical Transformer", tables[0]["rows"][1][0])

    def test_chinese_osd_script_resolution_for_pure_scan(self) -> None:
        lang, missing = ocr_engine.resolve_ocr_language(
            "auto",
            ["eng", "chi_sim", "osd"],
            [{"page": 1, "blocks": []}],
            {},
            osd_script="Han",
        )
        self.assertEqual(lang, "chi_sim+eng")
        self.assertEqual(missing, [])

    @unittest.skipUnless(pdf_utils.import_pymupdf(), "PyMuPDF required")
    def test_structured_paper_and_clean_md_merge_continuations_and_coverage(self) -> None:
        pdf = self.base / "complex_struct.pdf"
        out = self.base / "parsed_struct"
        make_complex_scientific_pdf(pdf)
        proc = self.run_cli(PARSE_CLI, ["--input", str(pdf), "--output", str(out), "--ocr", "never"])
        summary = json.loads(proc.stdout)
        self.assertGreater(summary["paragraphs"], 0)
        sp_path = out / "structured_paper.json"
        clean_md_path = out / "clean_paper.md"
        self.assertTrue(sp_path.is_file())
        self.assertTrue(clean_md_path.is_file())
        sp = json.loads(sp_path.read_text(encoding="utf-8"))
        cov = sp["structure_coverage"]
        self.assertTrue(cov["has_title"])
        self.assertTrue(cov["has_abstract"])
        self.assertEqual(cov["cross_page_merged_tables_count"], 1)
        self.assertEqual(cov["references_count"], 2)
        all_para_text = "\n".join(p["text"] for s in sp["sections"] for p in s["paragraphs"])
        self.assertIn("computational savings over naive baselines.", all_para_text)
        self.assertIn("computational savings", clean_md_path.read_text(encoding="utf-8"))
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("structured_paper.json", manifest["files"])
        self.assertIn("clean_paper.md", manifest["files"])

    def test_validate_result_quote_to_page_grounding(self) -> None:
        parsed = self.base / "parsed_ground"
        parsed.mkdir()
        (parsed / "document.json").write_text(json.dumps({
            "source": {"file_name": "demo.pdf", "sha256": hashlib.sha256(self.simple_pdf.read_bytes()).hexdigest()},
            "pages": [
                {"page": 1, "blocks": [{"id": "p0001_b001", "lines": [{"id": "p0001_b001_l01", "text": "Alpha baseline accuracy is 81.2%."}]}]},
                {"page": 2, "blocks": [{"id": "p0002_b001", "lines": [{"id": "p0002_b001_l01", "text": "Beta proposed method achieves 94.5%."}]}]},
            ],
        }), encoding="utf-8")
        case_p = self.base / "case_q.json"
        case_p.write_text(json.dumps({"case_id": "q-1", "output_contract": {"properties": {"status": {"type": "string"}}, "required": ["status"]}}), encoding="utf-8")
        res_p = self.base / "res_q.json"

        # 1. Quote on exact right page -> 0 warnings
        res_p.write_text(json.dumps({
            "case_id": "q-1", "status": "success",
            "sources": [{"pdf": "demo.pdf", "page": 2, "block_id": "p0002_b001", "quote": "Beta proposed method achieves 94.5%"}],
        }), encoding="utf-8")
        ok = json.loads(self.run_cli(VALIDATE_CLI, ["check", "--harness-contract", "--case", str(case_p), "--result", str(res_p), "--output-dir", str(self.base), "--parsed-dir", str(parsed)]).stdout)
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["checked_quote_count"], 1)
        self.assertEqual(ok["unverified_quote_count"], 0)
        self.assertEqual(ok["warnings"], [])

        # 2. Quote cited on wrong page 1 when actually on page 2 -> clear page-mismatch warning
        res_p.write_text(json.dumps({
            "case_id": "q-1", "status": "success",
            "sources": [{"pdf": "demo.pdf", "page": 1, "quote": "Beta proposed method achieves 94.5%"}],
        }), encoding="utf-8")
        wrong_pg = json.loads(self.run_cli(VALIDATE_CLI, ["check", "--harness-contract", "--case", str(case_p), "--result", str(res_p), "--output-dir", str(self.base), "--parsed-dir", str(parsed)]).stdout)
        self.assertTrue(wrong_pg["valid"])
        self.assertEqual(wrong_pg["unverified_quote_count"], 1)
        self.assertIn("matched on page(s) [2]", wrong_pg["warnings"][0])

        # 3. Fabricated quote -> unverified warning while remaining non-blocking
        res_p.write_text(json.dumps({
            "case_id": "q-1", "status": "success",
            "sources": [{"pdf": "demo.pdf", "page": 1, "quote": "Completely fabricated benchmark result 99.9%"}],
        }), encoding="utf-8")
        fab = json.loads(self.run_cli(VALIDATE_CLI, ["check", "--harness-contract", "--case", str(case_p), "--result", str(res_p), "--output-dir", str(self.base), "--parsed-dir", str(parsed)]).stdout)
        self.assertTrue(fab["valid"])
        self.assertEqual(fab["unverified_quote_count"], 1)
        self.assertIn("not matched on page 1", fab["warnings"][0])

    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler pdftotext required")
    def test_poppler_fallback_backend(self) -> None:
        out = self.base / "poppler_out"
        self.run_cli(PARSE_CLI, ["--input", str(self.simple_pdf), "--output", str(out), "--backend", "pdftotext", "--ocr", "never", "--no-tables"])
        doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["source"]["backend"], "pdftotext_bbox_layout")
        self.assertIn("synthetic", doc["pages"][0]["blocks"][0]["text"])

    def test_v3_grid_slot_conservation_header_path_self_check_and_assemble(self) -> None:
        # 1. Verify grid_audit slot conservation + header_path on synthetic table + overlap warning
        sys.path.insert(0, str(ROOT / "scripts"))
        import table_engine  # type: ignore

        tbl_ok = {
            "id": "p0001_t01", "page": 1, "bbox": [50.0, 100.0, 400.0, 200.0],
            "engine": "booktabs", "verification": "unverified",
            "rows": [["Model", "Score / Top-1"], ["Alpha", "94.5%"]],
            "header_row_count": 1,
            "column_headers": ["Model", "Metrics / Top-1"],
            "cell_objects": [
                {"row": 1, "column": 1, "rowspan": 1, "colspan": 1, "is_header": True, "value": "Model"},
                {"row": 1, "column": 2, "rowspan": 1, "colspan": 1, "is_header": True, "value": "Top-1"},
                {"row": 2, "column": 1, "rowspan": 1, "colspan": 1, "is_header": False, "value": "Alpha"},
                {"row": 2, "column": 2, "rowspan": 1, "colspan": 1, "is_header": False, "value": "94.5%"},
            ],
        }
        warns_ok = table_engine.enrich_table_cells_and_annotations([tbl_ok], [])
        self.assertEqual(warns_ok, [])
        self.assertTrue(tbl_ok["grid_audit"]["slot_conservation_ok"])
        self.assertEqual(tbl_ok["grid_audit"]["expected_slots"], 4)
        self.assertEqual(tbl_ok["cell_objects"][3]["header_path"], ["Metrics", "Top-1"])

        tbl_bad = {
            "id": "p0001_t02", "page": 1, "bbox": [50.0, 220.0, 400.0, 300.0],
            "engine": "booktabs", "verification": "unverified",
            "rows": [["A", "B"], ["1", "2"]],
            "header_row_count": 1, "column_headers": ["A", "B"],
            "cell_objects": [
                {"row": 1, "column": 1, "rowspan": 1, "colspan": 2, "is_header": True, "value": "A"},
                {"row": 1, "column": 2, "rowspan": 1, "colspan": 1, "is_header": True, "value": "OVERLAP"},
            ],
        }
        warns_bad = table_engine.enrich_table_cells_and_annotations([tbl_bad], [])
        self.assertFalse(tbl_bad["grid_audit"]["slot_conservation_ok"])
        self.assertTrue(any(w["code"] == "table_grid_slot_mismatch" for w in warns_bad))

        # 2. Verify parse_pdf emits self_check verdict & validate_result.py assemble with === answers.txt
        parsed = self.base / "v3_parsed" / "simple"
        p_sum = json.loads(self.run_cli(PARSE_CLI, ["--input", str(self.simple_pdf), "--output", str(parsed), "--ocr", "never"]).stdout)
        self.assertIn("self_check_verdict", p_sum)
        qc = json.loads((parsed / "qc_report.json").read_text(encoding="utf-8"))
        self.assertIn("self_check", qc)
        self.assertIn(qc["self_check"]["verdict"], ("pass", "warn", "fail"))

        case_p = self.base / "v3_case.json"
        case_p.write_text(json.dumps({
            "case_id": "V3-ASM-01",
            "output_contract": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "status", "answer", "sources", "artifacts"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["answered", "partial", "failed"]},
                    "answer": {"type": "string"},
                    "sources": {"type": "array"},
                    "artifacts": {"type": "array"},
                },
            },
        }), encoding="utf-8")
        ans_p = self.base / "v3_answers.txt"
        ans_p.write_text("=== answer\nParsed synthetic PDF cleanly on physical page 1.\n", encoding="utf-8")
        out_dir = self.base / "v3_out"
        asm_rep = json.loads(self.run_cli(VALIDATE_CLI, [
            "assemble", "--case", str(case_p), "--parsed-dir", str(self.base / "v3_parsed"),
            "--answers", str(ans_p), "--output-dir", str(out_dir), "--source-pdf", str(self.simple_pdf),
        ]).stdout)
        self.assertTrue(asm_rep["valid"])
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(res["case_id"], "V3-ASM-01")
        self.assertEqual(res["status"], "answered")
        self.assertIn("physical page 1", res["answer"])
        self.assertTrue((out_dir / "parsed" / "simple" / "document.json").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
