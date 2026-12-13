#!/usr/bin/env python3
"""v3.0 tests for slide-template-adapter: contract-aligned presentation.pptx naming,
placeholder geometry inspection, non-overlapping 2-col image/table/chart placement,
and independent template-adaptation-audit.json (master preservation + zero image distortion)."""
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


class TestTemplateAdapterV3(unittest.TestCase):
    def test_v3_template_adaptation_audit_and_zero_distortion(self) -> None:
        try:
            from PIL import Image
            from pptx import Presentation
        except ImportError:
            self.skipTest("Pillow or python-pptx not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            tpl = Presentation()
            s0 = tpl.slides.add_slide(tpl.slide_layouts[0])
            s0.shapes.title.text = "Placeholder Sample"
            tpl.save(str(inp / "org_template.pptx"))

            Image.new("RGB", (600, 300), (15, 118, 110)).save(inp / "chart_fig.png")
            (inp / "metrics.csv").write_text("Method,Score\nOurs,95.4\nBase,82.1\n", encoding="utf-8")
            (inp / "paper.md").write_text("Ours scored 95.4 vs Base 82.1 across benchmark tasks.\n", encoding="utf-8")
            (inp / "case.json").write_text(
                json.dumps({"case_id": "TPL_V3", "output_contract": {"pptx": {"type": "path", "value": "presentation.pptx"}}}),
                encoding="utf-8",
            )

            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            inv = json.loads((work / "pptx-inventory.json").read_text(encoding="utf-8"))
            self.assertTrue(inv["pptx_files"][0]["layouts"][0]["placeholders"][0].get("bounds_in"))

            spec = {
                "case_id": "TPL_V3",
                "mode": "from_template",
                "template_rel": "org_template.pptx",
                "deck_title": "Adapted Presentation",
                "slide_count_target": 2,
                "slides": [
                    {
                        "slide_number": 1,
                        "layout_index": 1,
                        "narrative_role": "results_visual",
                        "title": "Ours Scores 95.4 vs Base 82.1",
                        "bullets": ["Result: Ours reaches 95.4 compared to Base 82.1."],
                        "image_rel": "chart_fig.png",
                        "speaker_notes": {"transition": "Summary visual.", "emphasis": "Zero image stretch."},
                        "source_anchors": [{"source_rel": "paper.md", "locator": "L1", "quote": "Ours scored 95.4 vs Base 82.1 across benchmark tasks."}],
                        "verified_metrics": ["95.4", "82.1"],
                    },
                    {
                        "slide_number": 2,
                        "layout_index": 1,
                        "narrative_role": "benchmark_chart",
                        "title": "Editable Benchmark Comparison Chart",
                        "bullets": ["Native Chart: Backed directly by metrics.csv."],
                        "chart": {"source_rel": "metrics.csv", "category_col": "Method", "value_cols": ["Score"], "title": "Score"},
                        "speaker_notes": "Native editable chart preserves master theme.",
                        "source_anchors": [{"source_rel": "paper.md", "locator": "L1", "quote": "Ours scored 95.4 vs Base 82.1 across benchmark tasks."}],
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
            aud = json.loads((out / "template-adaptation-audit.json").read_text(encoding="utf-8"))
            self.assertTrue(aud["master_preserved"])
            self.assertTrue(aud["zero_image_distortion"])
            self.assertEqual(aud["images_checked"], 1)
            self.assertTrue((out / "template-adaptation-report.md").is_file())
            ver = subprocess.run([sys.executable, "-B", str(out / "verify_pptx_deck.py"), str(out), str(inp)], capture_output=True, text=True)
            self.assertEqual(ver.returncode, 0, ver.stdout + ver.stderr)


if __name__ == "__main__":
    unittest.main()
