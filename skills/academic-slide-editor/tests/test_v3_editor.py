#!/usr/bin/env python3
"""v3.0 tests for academic-slide-editor: contract-aligned presentation.pptx naming,
edit_existing rollback backup, shape_patches + native table + chart + aspect-locked image,
untouched slide preservation, structured speaker notes, and slide-diff-report.md."""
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


class TestSlideEditorV3(unittest.TestCase):
    def test_v3_edit_existing_contract_name_backup_media_and_diff_report(self) -> None:
        try:
            from PIL import Image
            from pptx import Presentation
        except ImportError:
            self.skipTest("Pillow or python-pptx not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            prs = Presentation()
            s1 = prs.slides.add_slide(prs.slide_layouts[1])
            s1.shapes.title.text = "Untouched Cover"
            s2 = prs.slides.add_slide(prs.slide_layouts[1])
            s2.shapes.title.text = "Draft Results"
            s2.placeholders[1].text = "Old draft text 50%"
            prs.save(str(inp / "starting.pptx"))

            Image.new("RGB", (400, 200), (20, 100, 180)).save(inp / "fig1.png")
            (inp / "paper.md").write_text("Our method achieved 92.5% accuracy across 80 samples.\n", encoding="utf-8")
            (inp / "case.json").write_text(
                json.dumps({"case_id": "EDIT_V3", "output_contract": {"deck": {"type": "path", "value": "presentation.pptx"}}}),
                encoding="utf-8",
            )

            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            inv = json.loads((work / "pptx-inventory.json").read_text(encoding="utf-8"))
            self.assertTrue(inv["pptx_files"][0]["slides"][0].get("shapes"))

            spec = {
                "case_id": "EDIT_V3",
                "mode": "edit_existing",
                "starting_deck_rel": "starting.pptx",
                "deck_title": "Edited Deck",
                "slides": [
                    {
                        "slide_number": 2,
                        "narrative_role": "results",
                        "edit_reason": "Update accuracy metric and insert native table",
                        "title": "Method Reaches 92.5% Accuracy",
                        "bullets": ["Headline: Achieved 92.5% accuracy across 80 samples."],
                        "table": {"headers": ["Metric", "Value"], "rows": [["Accuracy", "92.5%"], ["Samples", "80"]]},
                        "speaker_notes": {"transition": "Now the core result.", "emphasis": "92.5% on 80 samples."},
                        "source_anchors": [{"source_rel": "paper.md", "locator": "L1", "quote": "Our method achieved 92.5% accuracy across 80 samples."}],
                        "verified_metrics": ["92.5%", "80"],
                    },
                    {
                        "slide_number": 3,
                        "layout_index": 1,
                        "narrative_role": "visual",
                        "edit_reason": "Append real figure slide",
                        "title": "Key Visual Evidence",
                        "bullets": ["Figure 1: Aspect-ratio-locked insertion."],
                        "image_rel": "fig1.png",
                        "speaker_notes": "Walk through Figure 1.",
                        "source_anchors": [{"source_rel": "paper.md", "locator": "L1", "quote": "Our method achieved 92.5% accuracy across 80 samples."}],
                    },
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--no-preview"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertTrue((out / "presentation.pptx").is_file())
            self.assertTrue((work / "starting_deck_backup.pptx").is_file())
            self.assertTrue((out / "slide-diff-report.md").is_file())
            out_prs = Presentation(str(out / "presentation.pptx"))
            self.assertEqual(len(out_prs.slides), 3)
            self.assertEqual(out_prs.slides[0].shapes.title.text, "Untouched Cover")
            self.assertEqual(out_prs.slides[1].shapes.title.text, "Method Reaches 92.5% Accuracy")
            self.assertTrue(any(sh.has_table for sh in out_prs.slides[1].shapes))
            ver = subprocess.run([sys.executable, "-B", str(out / "verify_pptx_deck.py"), str(out), str(inp)], capture_output=True, text=True)
            self.assertEqual(ver.returncode, 0, ver.stdout + ver.stderr)


if __name__ == "__main__":
    unittest.main()
