#!/usr/bin/env python3
"""v2.0 feature tests for figure-series-style-unifier: RGB/short-hex harmonization, SVG profiling,
terms.csv auto-population, group slot binding, contact sheet, and non-blocking convergence."""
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
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import series_style_engine as m


class TestSeriesV2Features(unittest.TestCase):
    def test_short_hex_and_rgb_harmonization(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="#f00" stroke="rgb(0, 0, 255)" width="20" height="10"/><text style="fill:rgb(255,0,0)">N=12 mW</text></svg>'
        out = m.harmonize(svg, {"font_family": "DejaVu Sans"}, {"#ff0000": "#0072B2", "#0000ff": "#D55E00"}, {})
        self.assertIn('fill="#0072B2"', out)
        self.assertIn('stroke="#D55E00"', out)
        self.assertIn("fill:#0072B2", out)

    def test_init_profiles_svgs_and_imports_terms_csv(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "G01_V2"}), encoding="utf-8")
            (inp / "style.json").write_text(json.dumps({"font_family": "DejaVu Sans", "primary_color": "#0072B2"}), encoding="utf-8")
            (inp / "terms.csv").write_text("old,new\nOldTerm,NewTerm\n", encoding="utf-8")
            (inp / "series_a.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"><rect id="slot1" x="10" y="10" width="30" height="30" fill="#f00"/><text x="60" y="40" font-family="Times">OldTerm 5 mW</text></svg>',
                encoding="utf-8",
            )
            r = subprocess.run([sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["term_map_detected"], {"OldTerm": "NewTerm"})
            self.assertIn("#ff0000", idx["svg_profiles"]["series_a.svg"]["colors"])
            self.assertEqual(idx["svg_profiles"]["series_a.svg"]["slots"][0]["id"], "slot1")
            starter = json.loads((work / "series-spec.starter.json").read_text(encoding="utf-8"))
            self.assertEqual(starter["term_replacements"], {"OldTerm": "NewTerm"})

    def test_group_slot_binding_and_contact_sheet(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); work.mkdir(); out.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "G01_GRP"}), encoding="utf-8")
            (inp / "tube.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><circle cx="10" cy="10" r="8" fill="#0072B2"/></svg>', encoding="utf-8")
            (inp / "series_a.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100"><g id="grp_slot"><rect x="10" y="10" width="20" height="20" fill="#aaa"/></g><text x="60" y="50">N=10</text></svg>',
                encoding="utf-8",
            )
            spec = {
                "case_id": "G01_GRP",
                "style_tokens": {"font_family": "DejaVu Sans"},
                "target_svgs": ["series_a.svg"],
                "asset_bindings": {"series_a.svg": [{"target_id": "grp_slot", "asset": "tube.svg", "allow_group_replace": True, "slot_box": [10, 10, 20, 20]}]},
                "delivered_figures": [],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            r = subprocess.run([sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((work / "series_contact_sheet.png").is_file())
            cfg = json.loads((out / "unified-style-config.json").read_text(encoding="utf-8"))
            self.assertIn("consistency_audit", cfg)


if __name__ == "__main__":
    unittest.main()
