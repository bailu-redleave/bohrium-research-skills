#!/usr/bin/env python3
"""v3.1 regression tests for academic-slide-editor:
- Bug #1: fixfit ignores header/footer safe bands, never touches title (idx==0) or None inherited sizes -> 12pt, floor >= 13pt
- Bug #3: proportional table column widths never squash col 0 to 1 EMU
- Lossless edit_existing: starting_deck_backup.pptx in work+output, in-place table replacement (zero double-table overlap),
  untouched slides XML SHA-256 identical, before_after_diff.png rendering, and non-blocking soft warnings.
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


class TestSlideEditorV31(unittest.TestCase):
    def test_bug3_proportional_col_widths_never_crush_col0(self) -> None:
        total_w = 9_600_000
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
        sh.format_title_safely(prs, tsh, "Updated Widescreen Slide Title That Preserves Placeholder Height", is_cover=False)
        self.assertEqual(int(tsh.height), orig_h)
        self.assertGreater(int(tsh.width), int(0.80 * int(prs.slide_width)))

    def test_bug1_fixfit_preserves_master_title_and_footer(self) -> None:
        try:
            import contextlib
            with contextlib.redirect_stdout(sys.stderr):
                try:
                    import pymupdf as fitz
                except ImportError:
                    import fitz
            from pptx import Presentation
            from pptx.util import Inches, Pt
        except ImportError:
            self.skipTest("python-pptx or pymupdf not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pptx_p = root / "deck.pptx"
            pdf_p = root / "deck.pdf"
            prs = Presentation()
            sl = prs.slides.add_slide(prs.slide_layouts[1])
            sl.shapes.title.text = "Master Inherited Large Title"
            self.assertIsNone(sl.shapes.title.text_frame.paragraphs[0].runs[0].font.size)
            body = sl.placeholders[1]
            p0 = body.text_frame.paragraphs[0]
            r0 = p0.add_run()
            r0.text = "Body text line with explicit size"
            r0.font.size = Pt(15.0)
            prs.save(str(pptx_p))

            # Case A: PDF with ONLY footer touching bottom edge -> MUST NOT trigger fixfit!
            with fitz.open() as doc:
                pg = doc.new_page(width=720, height=405)
                pg.insert_text((36, 40), "Master Inherited Large Title", fontsize=28)
                pg.insert_text((36, 404), "Footer near edge", fontsize=9)  # in footer band >= 0.88*H
                doc.save(str(pdf_p))
            self.assertEqual(sh.detect_pdf_body_overflow_pages(pdf_p), [])
            self.assertEqual(sh.fixfit_pdf_overflow(pptx_p, pdf_p, pass_idx=1), [])

            # Case B: PDF with genuine body overflow into footer -> shrinks ONLY explicit body (floor >= 13pt), NEVER title!
            with fitz.open() as doc:
                pg = doc.new_page(width=720, height=405)
                pg.insert_text((36, 40), "Master Inherited Large Title", fontsize=28)
                pg.insert_text((36, 120), "Body starts in body band", fontsize=14)
                # Insert overflowing block spanning past right margin in body band
                pg.insert_text((650, 200), "Body text spilling well past right page border!!!", fontsize=14)
                doc.save(str(pdf_p))
            self.assertEqual(sh.detect_pdf_body_overflow_pages(pdf_p), [1])
            reps = sh.fixfit_pdf_overflow(pptx_p, pdf_p, pass_idx=1)
            self.assertEqual(len(reps), 1)
            prs2 = Presentation(str(pptx_p))
            self.assertIsNone(prs2.slides[0].shapes.title.text_frame.paragraphs[0].runs[0].font.size)
            new_body_pt = prs2.slides[0].placeholders[1].text_frame.paragraphs[0].runs[0].font.size.pt
            self.assertLess(new_body_pt, 15.0)
            self.assertGreaterEqual(new_body_pt, 13.0)

    def test_inplace_table_replacement_backup_and_before_after_diff(self) -> None:
        try:
            from PIL import Image
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError:
            self.skipTest("python-pptx or Pillow not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            s1 = prs.slides.add_slide(prs.slide_layouts[0])
            s1.shapes.title.text = "Untouched Cover Slide"
            s2 = prs.slides.add_slide(prs.slide_layouts[5])
            s2.shapes.title.text = "Benchmark Performance (Outdated)"
            tbl = s2.shapes.add_table(3, 3, Inches(0.8), Inches(1.8), Inches(8.0), Inches(2.5)).table
            for r_i, row in enumerate([["Catalyst", "FE", "J"], ["Bare Cu", "48.2", "120"], ["Cu-Ag", "84.0 (OLD)", "280"]]):
                for c_i, val in enumerate(row):
                    tbl.cell(r_i, c_i).text = val
            prs.save(str(inp / "starting_deck.pptx"))

            (inp / "updated_data.csv").write_text("Catalyst,FE (%),J (mA cm-2)\nBare Cu,48.2,120\nCu-Ag,88.4,350\n", encoding="utf-8")
            (inp / "case.json").write_text(
                json.dumps({
                    "case_id": "EDIT_V31",
                    "starting_deck": "starting_deck.pptx",
                    "output_contract": {
                        "primary_pptx": "edited_deck.pptx",
                        "required_fields": ["case_id", "status", "edits_applied", "backup_preserved", "overflow_checks", "uncertainty"],
                    },
                }),
                encoding="utf-8",
            )
            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            starter = json.loads((work / "deck-spec.starter.json").read_text(encoding="utf-8"))
            self.assertEqual(starter["mode"], "edit_existing")
            self.assertEqual(starter["starting_deck_rel"], "starting_deck.pptx")

            spec = {
                "case_id": "EDIT_V31",
                "mode": "edit_existing",
                "starting_deck_rel": "starting_deck.pptx",
                "deck_title": "Edited Electrocatalyst Deck",
                "slides": [
                    {
                        "slide_number": 2,
                        "narrative_role": "updated_table",
                        "edit_reason": "Replace outdated table with updated_data.csv",
                        "title": "Benchmark Performance (Updated to 88.4% FE)",
                        "table": {"source_rel": "updated_data.csv"},
                        "speaker_notes": "Highlight updated 88.4% FE at 350 mA cm-2.",
                        "source_anchors": [{"source_rel": "updated_data.csv", "locator": "L3", "quote": "Cu-Ag,88.4,350"}],
                        "verified_metrics": ["88.4", "350"],
                    }
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--no-preview"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertTrue((out / "edited_deck.pptx").is_file())
            self.assertTrue((out / "starting_deck_backup.pptx").is_file())
            self.assertTrue((work / "starting_deck_backup.pptx").is_file())
            self.assertTrue((out / "slide-diff-report.md").is_file())
            self.assertTrue((out / "evidence-map.md").is_file())

            out_prs = Presentation(str(out / "edited_deck.pptx"))
            # Slide 2 MUST have exactly ONE table (old outdated table replaced cleanly, zero overlap!)
            s2_tables = [s for s in out_prs.slides[1].shapes if s.has_table]
            self.assertEqual(len(s2_tables), 1)
            self.assertEqual(s2_tables[0].table.cell(2, 1).text, "88.4")
            self.assertGreater(s2_tables[0].table.columns[0].width, 500000)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["backup_preserved"])
            self.assertTrue(res["untouched_slides_preserved"]["all_xml_identical"])
            self.assertEqual(res["untouched_slides_preserved"]["slides"], [1])

            # Also verify render_before_after_diff directly with synthetic PNGs
            b1 = work / "b1.png"
            a1 = work / "a1.png"
            a2 = work / "a2.png"
            Image.new("RGB", (320, 180), (240, 240, 240)).save(b1)
            Image.new("RGB", (320, 180), (240, 240, 240)).save(a1)
            Image.new("RGB", (320, 180), (20, 80, 140)).save(a2)
            dm = sh.render_before_after_diff([b1], [a1, a2], {2}, work / "diff_test.png")
            self.assertIsNotNone(dm)
            self.assertTrue((work / "diff_test.png").is_file())
            self.assertEqual(dm["rows"], 2)

            # Verify 0 false warnings on clean untouched-slide preservation and delivery-hashes.json present!
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["warnings"], [])
            self.assertTrue((out / "delivery-hashes.json").is_file())
            ver = subprocess.run([sys.executable, "-B", str(out / "verify_pptx_deck.py"), str(out), str(inp)], capture_output=True, text=True)
            self.assertEqual(ver.returncode, 0, ver.stdout + ver.stderr)

    def test_v311_cross_run_patch_textbox_fallback_picture_replace_and_slide_delete(self) -> None:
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
            old_img = root / "old.png"
            new_img = inp / "new_fig.png"
            Image.new("RGB", (400, 260), (180, 40, 40)).save(old_img)
            Image.new("RGB", (400, 260), (20, 120, 90)).save(new_img)

            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            # Slide 1: split-run text for cross-run shape_patch test
            s1 = prs.slides.add_slide(prs.slide_layouts[1])
            s1.shapes.title.text = "Split-Run Patch Slide"
            p0 = s1.placeholders[1].text_frame.paragraphs[0]
            r1 = p0.add_run(); r1.text = "Yield was 84."
            r2 = p0.add_run(); r2.text = "0% in draft"
            # Slide 2: Title Only layout with NO body placeholder + existing image + textbox
            s2 = prs.slides.add_slide(prs.slide_layouts[5])
            s2.shapes.title.text = "Title-Only Slide With TextBox & Old Picture"
            tb = s2.shapes.add_textbox(Inches(0.6), Inches(2.0), Inches(5.0), Inches(3.5))
            tb.text_frame.text = "Old textbox draft text"
            s2.shapes.add_picture(str(old_img), Inches(6.5), Inches(2.0), width=Inches(5.0))
            # Slide 3: Redundant slide marked for deletion
            s3 = prs.slides.add_slide(prs.slide_layouts[1])
            s3.shapes.title.text = "Redundant Appendix Slide To Delete"
            prs.save(str(inp / "starting_deck.pptx"))

            (inp / "case.json").write_text(
                json.dumps({"case_id": "EDIT_V311", "starting_deck": "starting_deck.pptx", "output_contract": {"primary_pptx": "edited_v311.pptx"}}),
                encoding="utf-8",
            )
            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)

            spec = {
                "case_id": "EDIT_V311",
                "mode": "edit_existing",
                "deck_title": "Hardened Editor Test",
                "slides": [
                    {
                        "slide_number": 1,
                        "narrative_role": "patched_metric",
                        "title": "Split-Run Patch Slide",
                        "shape_patches": [{"find": "84.0%", "replace": "88.4%"}],
                        "speaker_notes": "Cross-run patch updated 84.0% to 88.4%.",
                        "source_anchors": [{"source_rel": "starting_deck.pptx", "locator": "Slide 1", "quote": "Yield was 84.0% in draft"}],
                    },
                    {
                        "slide_number": 2,
                        "narrative_role": "textbox_and_pic_replace",
                        "title": "**Updated** Figure & TextBox",
                        "bullets": ["**Updated**: Replaced old figure in-place and updated body TextBox."],
                        "image_rel": "./new_fig.png",
                        "speaker_notes": "Verify textbox update and in-place picture swap.",
                        "source_anchors": [{"source_rel": "starting_deck.pptx", "locator": "Slide 2", "quote": "Title-Only Slide With TextBox & Old Picture"}],
                    },
                    {"slide_number": 3, "delete": True},
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--no-preview"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            out_prs = Presentation(str(out / "edited_v311.pptx"))
            self.assertEqual(len(out_prs.slides), 2)  # Slide 3 cleanly deleted!
            self.assertIn("88.4%", out_prs.slides[0].placeholders[1].text)
            s2_txt = " ".join(s.text for s in out_prs.slides[1].shapes if s.has_text_frame)
            self.assertIn("Replaced old figure in-place", s2_txt)
            self.assertNotIn("**", s2_txt)
            s2_pics = [s for s in out_prs.slides[1].shapes if s.shape_type == 13]
            self.assertEqual(len(s2_pics), 1)  # Old picture replaced in-place, zero overlap!
            self.assertEqual(s2_pics[0].image.blob, new_img.read_bytes())

    def test_v312_scoped_shape_patch_clean_table_cell_visible_metrics_and_strict_verify(self) -> None:
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as exc:
            raise RuntimeError(f"python-pptx required: {exc}") from exc

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            (inp / "paper.md").write_text("Headline recovery is 91.4% across 64 batches.\n", encoding="utf-8")

            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            s1 = prs.slides.add_slide(prs.slide_layouts[6])  # Blank
            tb1 = s1.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(4.0), Inches(1.0))
            tb1.text_frame.text = "Baseline"
            tb2 = s1.shapes.add_textbox(Inches(0.5), Inches(2.0), Inches(4.0), Inches(1.0))
            tb2.text_frame.text = "Baseline"
            tbl = s1.shapes.add_table(2, 2, Inches(5.0), Inches(1.0), Inches(5.0), Inches(2.0)).table
            tbl.cell(0, 0).text = "Baseline"
            c10 = tbl.cell(1, 0).text_frame
            c10.paragraphs[0].text = "old"
            c10.add_paragraph().text = "leftover"
            prs.save(str(inp / "starting.pptx"))

            id1, id2 = tb1.shape_id, tb2.shape_id
            (inp / "case.json").write_text(json.dumps({"case_id": "EDIT_V312", "starting_deck": "starting.pptx"}), encoding="utf-8")
            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)

            # 1. Scoped shape_patch + multi-paragraph table_patch
            spec = {
                "case_id": "EDIT_V312",
                "mode": "edit_existing",
                "starting_deck_rel": "starting.pptx",
                "deck_title": "Scoped Patch Test",
                "slides": [{
                    "slide_number": 1,
                    "narrative_role": "scoped_patch",
                    "title": "Scoped Patch",
                    "shape_patches": [{"shape_id": id1, "find": "Baseline", "replace": "Updated"}],
                    "table_patches": [{"row": 1, "col": 0, "value": "new"}],
                    "speaker_notes": "Updated only shape 1 and cell (1,0).",
                    "source_anchors": [{"source_rel": "paper.md", "locator": "L1", "quote": "Headline recovery is 91.4% across 64 batches."}],
                }],
            }
            sp = work / "spec_patch.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run([sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--no-preview"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            out_prs = Presentation(str(out / "academic-presentation.pptx"))
            by_id = {s.shape_id: s for s in out_prs.slides[0].shapes}
            self.assertEqual(by_id[id1].text_frame.text.strip(), "Updated")
            self.assertEqual(by_id[id2].text_frame.text.strip(), "Baseline")  # Must NOT leak!
            out_tbl = next(s.table for s in out_prs.slides[0].shapes if s.has_table)
            self.assertEqual(out_tbl.cell(0, 0).text.strip(), "Baseline")  # Must NOT leak!
            self.assertEqual([p.text for p in out_tbl.cell(1, 0).text_frame.paragraphs], ["new"])  # No leftover!

            # 2. verify_pptx_deck.py must pass on real input and FAIL on empty input or missing audit/hashes
            ver_py = out / "verify_pptx_deck.py"
            self.assertEqual(subprocess.run([sys.executable, "-B", str(ver_py), str(out), str(inp)], capture_output=True, text=True).returncode, 0)
            empty_in = root / "empty_in"
            empty_in.mkdir()
            self.assertEqual(subprocess.run([sys.executable, "-B", str(ver_py), str(out), str(empty_in)], capture_output=True, text=True).returncode, 1)
            (out / "delivery-hashes.json").unlink()
            self.assertEqual(subprocess.run([sys.executable, "-B", str(ver_py), str(out), str(inp)], capture_output=True, text=True).returncode, 1)

            # 3. Fabricated visible metric (99.987%) must fail --strict even when verified_metrics is valid
            out_bad = root / "out_bad"
            bad_spec = {
                "case_id": "EDIT_V312",
                "mode": "from_template",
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
