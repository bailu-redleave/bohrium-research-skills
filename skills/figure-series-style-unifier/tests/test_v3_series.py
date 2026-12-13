#!/usr/bin/env python3
"""v3.0 tests for figure-series-style-unifier: font_size_map & border_radius harmonization,
SVG text-boundary clip warnings, anchor-locked series-prompt-pack.md, swatch contact sheet, and series-style-guide.md."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "series_style_engine.py"


class TestSeriesV3(unittest.TestCase):
    def test_v3_prompt_pack_fontsize_radius_clip_audit_and_style_guide(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            svg_a = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 180">'
                '<rect id="card" x="10" y="10" width="280" height="160" rx="2" ry="2" fill="#ff0000" stroke="#333333"/>'
                '<text x="20" y="45" font-family="Times" font-size="11">OldStage</text>'
                '<text x="260" y="90" font-family="Times" font-size="14">VeryLongLabelExtendingPastEdge</text>'
                '</svg>'
            )
            (inp / "panel_a.svg").write_text(svg_a, encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "SER_V3"}), encoding="utf-8")
            r1 = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertTrue((work / "series-prompt-pack.md").is_file())

            spec = {
                "case_id": "SER_V3",
                "style_tokens": {"font_family": "DejaVu Sans", "primary_color": "#0072b2", "font_size_map": {"11": "13"}, "border_radius": "8"},
                "color_remapping": {"#ff0000": "#0072b2"},
                "term_replacements": {"OldStage": "CanonicalStage"},
                "target_svgs": ["panel_a.svg"],
                "png_previews": True,
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run([sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            out_svg = (out / "panel_a.svg").read_text(encoding="utf-8")
            self.assertIn('rx="8"', out_svg)
            self.assertIn('font-size="13"', out_svg)
            self.assertIn("CanonicalStage", out_svg)
            self.assertTrue((out / "series-style-guide.md").is_file())
            cfg = json.loads((out / "unified-style-config.json").read_text(encoding="utf-8"))
            self.assertIn("panel_a.svg", cfg["consistency_audit"]["text_clip_warnings"])


if __name__ == "__main__":
    unittest.main()
