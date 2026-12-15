#!/usr/bin/env python3
"""v3.1 regression tests for slide-template-adapter:
- Bug #1: fixfit ignores header/footer safe bands, protects title (idx==0) & inherited None sizes, body floor >= 13pt
- Bug #3: proportional table column widths never squash col 0 to 1 EMU
- Full 4:3 -> 16:9 migrate_from_starting: migrates native tables, native charts, aspect-locked pictures,
  bullets, and notes onto target 16:9 master preserving theme XML, title hierarchy, and zero distortion.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "ppt_engine.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import slide_helpers as sh


class TestTemplateAdapterV31(unittest.TestCase):
    def test_bug3_proportional_col_widths_never_crush_col0(self) -> None:
        total_w = 10_500_000
        widths = sh.compute_proportional_col_widths([4, 4, 4, 4, 4, 28], total_w, min_frac=0.08)
        self.assertEqual(sum(widths), total_w)
        self.assertGreater(widths[0], int(total_w * 0.06))

    def test_set_shape_rect_preserves_inherited_title_height(self) -> None:
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as exc:
            raise RuntimeError(f"python-pptx required: {exc}") from exc
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        tsh = sl.shapes.title
        orig_h = int(tsh.height)
        self.assertGreater(orig_h, 0)
        sh.format_title_safely(prs, tsh, "Migrated 16:9 Slide Title That Preserves Inherited Placeholder Height", is_cover=False)
        self.assertEqual(int(tsh.height), orig_h)
        self.assertGreater(int(tsh.width), int(0.80 * int(prs.slide_width)))

    def test_bug1_fixfit_ignores_footer_and_preserves_title_hierarchy(self) -> None:
        try:
            import contextlib
            with contextlib.redirect_stdout(sys.stderr):
                try:
                    import pymupdf as fitz
                except ImportError:
                    import fitz
            from pptx import Presentation
            from pptx.util import Pt
        except ImportError:
            self.skipTest("python-pptx or pymupdf not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pptx_p = root / "tpl_deck.pptx"
            pdf_p = root / "tpl_deck.pdf"
            prs = Presentation()
            sl = prs.slides.add_slide(prs.slide_layouts[1])
            sl.shapes.title.text = "Master 32pt Inherited Heading"
            self.assertIsNone(sl.shapes.title.text_frame.paragraphs[0].runs[0].font.size)
            run = sl.placeholders[1].text_frame.paragraphs[0].add_run()
            run.text = "Body bullet text"
            run.font.size = Pt(14.5)
            prs.save(str(pptx_p))

            # Footer/border near edge MUST NOT trigger fixfit
            with fitz.open() as doc:
                pg = doc.new_page(width=960, height=540)
                pg.insert_text((40, 48), "Master 32pt Inherited Heading", fontsize=30)
                pg.insert_text((40, 538), "Template Footer Bar", fontsize=10)
                doc.save(str(pdf_p))
            self.assertEqual(sh.detect_pdf_body_overflow_pages(pdf_p), [])
            self.assertEqual(sh.fixfit_pdf_overflow(pptx_p, pdf_p, pass_idx=1), [])

            # Genuine body overflow -> shrinks ONLY explicit body to >= 13pt, title remains None!
            with fitz.open() as doc:
                pg = doc.new_page(width=960, height=540)
                pg.insert_text((40, 48), "Master 32pt Inherited Heading", fontsize=30)
                pg.insert_text((880, 260), "Body content spilling past right boundary!", fontsize=14)
                doc.save(str(pdf_p))
            self.assertEqual(sh.detect_pdf_body_overflow_pages(pdf_p), [1])
            reps = sh.fixfit_pdf_overflow(pptx_p, pdf_p, pass_idx=1)
            self.assertEqual(len(reps), 1)
            prs2 = Presentation(str(pptx_p))
            self.assertIsNone(prs2.slides[0].shapes.title.text_frame.paragraphs[0].runs[0].font.size)
            self.assertGreaterEqual(prs2.slides[0].placeholders[1].text_frame.paragraphs[0].runs[0].font.size.pt, 13.0)

    def test_migrate_from_starting_4x3_to_16x9_full_objects(self) -> None:
        try:
            from PIL import Image
            from pptx import Presentation
            from pptx.chart.data import CategoryChartData
            from pptx.enum.chart import XL_CHART_TYPE
            from pptx.util import Inches
        except ImportError:
            self.skipTest("python-pptx or Pillow not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()

            # Build 4:3 source deck with cover, bullets, native table, native line chart, and picture
            src = Presentation()
            src.slide_width = Inches(10.0)
            src.slide_height = Inches(7.5)
            s1 = src.slides.add_slide(src.slide_layouts[0])
            s1.shapes.title.text = "Legacy 4:3 Research Deck"
            s1.placeholders[1].text = "Original Subtitle"
            s2 = src.slides.add_slide(src.slide_layouts[5])
            s2.shapes.title.text = "Benchmark Table (4:3)"
            tbl = s2.shapes.add_table(3, 6, Inches(0.5), Inches(1.8), Inches(9.0), Inches(2.6)).table
            hdrs = ["ID", "FE", "J", "V", "Ret", "Extended Catalyst Description"]
            rows = [["Cu", "48.2", "120", "3.45", "61.0", "Bare stepped copper baseline"], ["CuAg", "88.4", "350", "2.86", "98.2", "Tandem Ag island on Cu dendrite"]]
            for ci, h in enumerate(hdrs):
                tbl.cell(0, ci).text = h
            for ri, row in enumerate(rows, 1):
                for ci, v in enumerate(row):
                    tbl.cell(ri, ci).text = v
            s3 = src.slides.add_slide(src.slide_layouts[5])
            s3.shapes.title.text = "Stability Trend Chart (4:3)"
            cd = CategoryChartData()
            cd.categories = ["0h", "50h", "100h"]
            cd.add_series("C2+ FE (%)", (88.4, 87.5, 86.8))
            s3.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(0.8), Inches(1.8), Inches(8.0), Inches(4.5), cd)
            s3.notes_slide.notes_text_frame.text = "Preserved original speaker notes for chart."
            img_p = root / "tmp_fig.png"
            Image.new("RGB", (600, 300), (15, 118, 110)).save(img_p)
            s4 = src.slides.add_slide(src.slide_layouts[5])
            s4.shapes.title.text = "Microscopy Figure (4:3)"
            s4.shapes.add_picture(str(img_p), Inches(1.0), Inches(2.0), width=Inches(6.0))
            src.save(str(inp / "source_deck_4x3.pptx"))

            # Build 16:9 target master template
            tpl = Presentation()
            tpl.slide_width = Inches(13.333)
            tpl.slide_height = Inches(7.5)
            ts = tpl.slides.add_slide(tpl.slide_layouts[0])
            ts.shapes.title.text = "Target 16:9 Master Sample"
            tpl.save(str(inp / "target_template_16x9.pptx"))

            (inp / "case.json").write_text(
                json.dumps({
                    "case_id": "ADAPT_V31",
                    "source_deck": "source_deck_4x3.pptx",
                    "target_template": "target_template_16x9.pptx",
                    "output_contract": {
                        "primary_pptx": "adapted_16x9_deck.pptx",
                        "required_fields": ["case_id", "status", "master_inherited", "aspect_ratio_adapted", "zero_distortion_verified", "uncertainty"],
                    },
                }),
                encoding="utf-8",
            )

            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            starter = json.loads((work / "deck-spec.starter.json").read_text(encoding="utf-8"))
            self.assertEqual(starter["mode"], "migrate_from_starting")
            self.assertEqual(len(starter["slides"]), 4)

            sp = work / "deck-spec.json"
            sp.write_text(json.dumps(starter, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--no-preview"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            out_pptx = out / "adapted_16x9_deck.pptx"
            self.assertTrue(out_pptx.is_file())
            aud = json.loads((out / "template-adaptation-audit.json").read_text(encoding="utf-8"))
            self.assertTrue(aud["master_preserved"])
            self.assertTrue(aud["master_theme_xml_unchanged"])
            self.assertTrue(aud["title_hierarchy_preserved"])
            self.assertTrue(aud["template_dimensions_match"])
            self.assertTrue(aud["zero_image_distortion"])
            self.assertEqual(aud["out_of_bounds_shapes"], [])
            self.assertEqual(aud["tables_count"], 1)
            self.assertEqual(aud["charts_count"], 1)
            self.assertEqual(aud["images_checked"], 1)

            # Verify migrated table col 0 not crushed and migrated chart values preserved!
            out_prs = Presentation(str(out_pptx))
            self.assertEqual(len(out_prs.slides), 4)
            t_sh = next(s for s in out_prs.slides[1].shapes if s.has_table)
            self.assertGreater(t_sh.table.columns[0].width, 500000)
            c_sh = next(s for s in out_prs.slides[2].shapes if s.has_chart)
            self.assertEqual(list(c_sh.chart.series[0].values), [88.4, 87.5, 86.8])
            self.assertIn("Preserved original speaker notes", out_prs.slides[2].notes_slide.notes_text_frame.text)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["master_inherited"])
            self.assertTrue(res["zero_distortion_verified"])
            self.assertIn("13.33", str(res["aspect_ratio_adapted"]))

            ver = subprocess.run([sys.executable, "-B", str(out / "verify_pptx_deck.py"), str(out), str(inp)], capture_output=True, text=True)
            self.assertEqual(ver.returncode, 0, ver.stdout + ver.stderr)
            self.assertTrue((out / "delivery-hashes.json").is_file())
            self.assertGreaterEqual(aud["notes_slide_count"], 1)

    def test_v311_placeholder_media_two_column_and_grouped_shapes_migration(self) -> None:
        try:
            from PIL import Image
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as exc:
            raise RuntimeError(f"python-pptx & Pillow required: {exc}") from exc

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            img_p = root / "ph_img.png"
            Image.new("RGB", (480, 320), (30, 64, 175)).save(img_p)

            # Build tricky 4:3 source deck:
            # Slide 1: picture inserted INSIDE a PicturePlaceholder (is_placeholder=True, shape_type==14!)
            # Slide 2: Two Content layout (2 text columns!)
            # Slide 3: Bullets + Picture on same slide (must NOT overlap!) + Grouped shape!
            src = Presentation()
            src.slide_width = Inches(10.0)
            src.slide_height = Inches(7.5)
            s1 = src.slides.add_slide(src.slide_layouts[8])  # Picture with Caption
            s1.shapes.title.text = "Placeholder-Embedded Picture Slide"
            s1.placeholders[1].insert_picture(str(img_p))
            s1.placeholders[2].text = "Caption: Embedded placeholder figure."

            s2 = src.slides.add_slide(src.slide_layouts[3])  # Two Content
            s2.shapes.title.text = "Two-Column Comparison Slide"
            s2.placeholders[1].text = "Left Column: Bare Cu baseline."
            s2.placeholders[2].text = "Right Column: Tandem Cu-Ag catalyst."

            s3 = src.slides.add_slide(src.slide_layouts[1])
            s3.shapes.title.text = "Bullets Plus Picture & Group"
            s3.placeholders[1].text = "Key Point: **88.4%** FE maintained over 100 h."
            s3.shapes.add_picture(str(img_p), Inches(5.0), Inches(2.0), width=Inches(4.2))
            grp = s3.shapes.add_group_shape()
            gtb = grp.shapes.add_textbox(Inches(5.2), Inches(5.8), Inches(3.8), Inches(0.8))
            gtb.text_frame.text = "Grouped Annotation Note"
            src.save(str(inp / "tricky_4x3.pptx"))

            tpl = Presentation()
            tpl.slide_width = Inches(13.333)
            tpl.slide_height = Inches(7.5)
            tpl.slides.add_slide(tpl.slide_layouts[0]).shapes.title.text = "Template Cover"
            tpl.save(str(inp / "target_16x9.pptx"))

            (inp / "case.json").write_text(
                json.dumps({"case_id": "ADAPT_V311", "source_deck": "tricky_4x3.pptx", "target_template": "target_16x9.pptx", "output_contract": {"primary_pptx": "adapted_v311.pptx"}}),
                encoding="utf-8",
            )
            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            starter = json.loads((work / "deck-spec.starter.json").read_text(encoding="utf-8"))
            sp = work / "spec.json"
            sp.write_text(json.dumps(starter, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--no-preview"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            out_prs = Presentation(str(out / "adapted_v311.pptx"))
            self.assertEqual(len(out_prs.slides), 3)
            # Slide 1: PlaceholderPicture (shape_type==14) MUST be migrated!
            s1_pics = [s for s in out_prs.slides[0].shapes if sh.is_picture_shape(s)]
            self.assertEqual(len(s1_pics), 1)
            # Slide 2: BOTH columns of Two Content slide MUST be present!
            s2_txt = " ".join(s.text for s in out_prs.slides[1].shapes if s.has_text_frame)
            self.assertIn("Left Column", s2_txt)
            self.assertIn("Right Column", s2_txt)
            # Slide 3: left bullets, right picture (no overlap!), AND grouped textbox preserved, zero raw '**'!
            s3_txt = " ".join(s.text for s in out_prs.slides[2].shapes if s.has_text_frame)
            self.assertIn("88.4%", s3_txt)
            self.assertNotIn("**", s3_txt)
            self.assertIn("Grouped Annotation Note", s3_txt)
            s3_pic = next(s for s in out_prs.slides[2].shapes if sh.is_picture_shape(s))
            self.assertGreaterEqual(int(s3_pic.left), int(0.50 * int(out_prs.slide_width)))
            aud = json.loads((out / "template-adaptation-audit.json").read_text(encoding="utf-8"))
            self.assertTrue(aud["zero_image_distortion"])
            self.assertEqual(aud["out_of_bounds_shapes"], [])

    def test_v312_two_col_plus_multi_image_full_notes_visible_metrics_and_strict_verify(self) -> None:
        try:
            from PIL import Image
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as exc:
            raise RuntimeError(f"python-pptx & Pillow required: {exc}") from exc

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            (inp / "paper.md").write_text("Headline recovery is 91.4% across 64 batches.\n", encoding="utf-8")
            img_a, img_b = root / "a.png", root / "b.png"
            Image.new("RGB", (400, 250), (200, 30, 30)).save(img_a)
            Image.new("RGB", (400, 250), (30, 60, 210)).save(img_b)

            # Build 4:3 Two Content slide with BOTH 2 text columns + 2 side-by-side images + 385-char notes
            src = Presentation()
            src.slide_width = Inches(10.0)
            src.slide_height = Inches(7.5)
            s1 = src.slides.add_slide(src.slide_layouts[0])
            s1.shapes.title.text = "Cover Page"
            s2 = src.slides.add_slide(src.slide_layouts[3])  # Two Content
            s2.shapes.title.text = "Comparing baseline and treatment"
            s2.placeholders[1].text = "Left conclusion"
            s2.placeholders[2].text = "Right conclusion"
            s2.shapes.add_picture(str(img_a), Inches(1.0), Inches(4.0), width=Inches(3.0))
            s2.shapes.add_picture(str(img_b), Inches(6.0), Inches(4.0), width=Inches(3.0))
            long_notes = "A" * 380 + "FINAL"
            s2.notes_slide.notes_text_frame.text = long_notes
            src.save(str(inp / "source.pptx"))

            tpl = Presentation()
            tpl.slide_width = Inches(13.333)
            tpl.slide_height = Inches(7.5)
            tpl.slides.add_slide(tpl.slide_layouts[0]).shapes.title.text = "Template Cover"
            tpl.save(str(inp / "template.pptx"))

            (inp / "case.json").write_text(
                json.dumps({"case_id": "ADAPT_V312", "source_deck": "source.pptx", "target_template": "template.pptx"}),
                encoding="utf-8",
            )
            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)

            # 1. Starter spec must NOT truncate 385-char notes to 300 chars!
            starter = json.loads((work / "deck-spec.starter.json").read_text(encoding="utf-8"))
            self.assertEqual(starter["slides"][1]["speaker_notes"], long_notes)

            # 2. Even if spec has a 300-char prefix, build restores full 385-char notes AND preserves 2 cols + 2 disjoint images
            starter["slides"][1]["speaker_notes"] = long_notes[:300]
            sp = work / "spec.json"
            sp.write_text(json.dumps(starter, indent=2), encoding="utf-8")
            r2 = subprocess.run([sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--no-preview"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            out_prs = Presentation(str(out / "academic-presentation.pptx"))
            out_s2 = out_prs.slides[1]
            s2_txt = " ".join(s.text for s in out_s2.shapes if s.has_text_frame)
            self.assertIn("Left conclusion", s2_txt)
            self.assertIn("Right conclusion", s2_txt)
            self.assertEqual(out_s2.notes_slide.notes_text_frame.text.strip(), long_notes)
            self.assertIn("FINAL", (out / "speaker-notes.md").read_text(encoding="utf-8"))

            pics = [s for s in out_s2.shapes if sh.is_picture_shape(s)]
            self.assertEqual(len(pics), 2)
            # Disjoint bounding boxes: right edge of left pic <= left edge of right pic
            pics_sorted = sorted(pics, key=lambda p: int(p.left))
            self.assertLessEqual(int(pics_sorted[0].left) + int(pics_sorted[0].width), int(pics_sorted[1].left))
            aud = json.loads((out / "template-adaptation-audit.json").read_text(encoding="utf-8"))
            self.assertEqual(aud["overlapping_pairs"], [])
            self.assertEqual(aud["out_of_bounds_shapes"], [])
            self.assertTrue(aud["zero_image_distortion"])

            # 3. verify_pptx_deck.py must pass on real input and FAIL on empty input or deleted audit/hashes
            ver_py = out / "verify_pptx_deck.py"
            self.assertEqual(subprocess.run([sys.executable, "-B", str(ver_py), str(out), str(inp)], capture_output=True, text=True).returncode, 0)
            empty_in = root / "empty_in"
            empty_in.mkdir()
            self.assertEqual(subprocess.run([sys.executable, "-B", str(ver_py), str(out), str(empty_in)], capture_output=True, text=True).returncode, 1)
            (out / "delivery-hashes.json").unlink()
            self.assertEqual(subprocess.run([sys.executable, "-B", str(ver_py), str(out), str(inp)], capture_output=True, text=True).returncode, 1)

            # 4. Fabricated visible metric (99.987%) must fail --strict even when verified_metrics is valid
            out_bad = root / "out_bad"
            bad_spec = {
                "case_id": "ADAPT_V312",
                "mode": "from_template",
                "template_rel": "template.pptx",
                "deck_title": "Metric Guard",
                "slides": [{
                    "slide_number": 1,
                    "layout_index": 1,
                    "narrative_role": "results",
                    "title": "Fabricated Metric",
                    "bullets": ["Achieves 99.987% recovery across 64 batches."],
                    "verified_metrics": ["91.4%"],
                    "speaker_notes": "Present results.",
                    "source_anchors": [{"source_rel": "paper.md", "locator": "L1", "quote": "Headline recovery is 91.4% across 64 batches."}],
                }],
            }
            sp_bad = work / "spec_bad.json"
            sp_bad.write_text(json.dumps(bad_spec, indent=2), encoding="utf-8")
            r_bad = subprocess.run([sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp_bad), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out_bad), "--no-preview", "--strict"], capture_output=True, text=True)
            self.assertEqual(r_bad.returncode, 1)
            val_bad = json.loads((out_bad / "validation.json").read_text(encoding="utf-8"))
            self.assertTrue(any("99.987%" in e for e in val_bad["errors"]), val_bad["errors"])


if __name__ == "__main__":
    unittest.main()
