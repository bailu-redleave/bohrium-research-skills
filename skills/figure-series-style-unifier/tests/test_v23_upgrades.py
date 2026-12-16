#!/usr/bin/env python3
"""v2.3.0 upgrades: nested style.json hoisting, relative asset resolution, <g> slot profiling,
prompt-pack on init, text-clip audit, swatch contact sheet, generalized dir mirroring, and raster --input-dir."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "series_style_engine.py"


class TestV23Upgrades(unittest.TestCase):
    def test_nested_style_relative_assets_group_slots_and_prompt_pack(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            series = inp / "inputs" / "series"
            series.mkdir(parents=True)
            (series / "style.json").write_text(
                json.dumps(
                    {
                        "typography": {"font_family": "DejaVu Sans"},
                        "palette": {"primary": "#0072B2", "secondary": "#D55E00", "panel_bg": "#FFFFFF"},
                        "geometry": {"stroke_width_px": 2.5, "rect_border_radius_px": 9},
                    }
                ),
                encoding="utf-8",
            )
            (series / "assets_map.json").write_text(
                json.dumps({"tube": "sample_tube.svg"}),
                encoding="utf-8",
            )
            (series / "sample_tube.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
                '<rect x="4" y="4" width="32" height="32" rx="4" fill="#0072B2"/>'
                '</svg>',
                encoding="utf-8",
            )
            (series / "series_a.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 160">'
                '<rect id="card" x="10" y="10" width="280" height="140" rx="2" ry="2" fill="#FFFFFF" stroke="#ff0000" stroke-width="1"/>'
                '<g id="bio_vessel"><rect x="20" y="30" width="40" height="40" fill="#ff0000"/></g>'
                '<text x="20" y="110" font-family="Times" font-size="11">Control 5 mW</text>'
                '<text x="250" y="135" font-family="Times" font-size="14">LongClippedTextPastEdge</text>'
                '</svg>',
                encoding="utf-8",
            )
            (inp / "case.json").write_text(
                json.dumps(
                    {
                        "case_id": "SER_V23",
                        "output_contract": {
                            "required_files": ["figures/", "nested/series_a.svg", "series-style-guide.md"]
                        },
                    }
                ),
                encoding="utf-8",
            )

            r_init = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            self.assertTrue((work / "series-prompt-pack.md").is_file())
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["assets_resolved"].get("sample_tube.svg"), "inputs/series/sample_tube.svg")
            prof = idx["svg_profiles"]["inputs/series/series_a.svg"]
            self.assertIn("11", prof["font_sizes"])
            self.assertIn("2", prof["border_radii"])
            self.assertTrue(any(s["id"] == "bio_vessel" and s.get("allow_group_replace") for s in prof["slots"]))

            starter = json.loads((work / "series-spec.starter.json").read_text(encoding="utf-8"))
            self.assertEqual(starter["style_tokens"]["stroke_width"], "2.5")
            self.assertEqual(starter["style_tokens"]["border_radius"], 9)
            starter["color_remapping"] = {"#ff0000": "#0072B2"}
            starter["style_tokens"]["font_size_map"] = {"11": "13"}
            # Bind using sibling relative filename (just like assets_map.json)
            starter["asset_bindings"] = {
                "inputs/series/series_a.svg": [
                    {"target_id": "bio_vessel", "asset": "sample_tube.svg", "allow_group_replace": True}
                ]
            }
            sp = work / "series-spec.json"
            sp.write_text(json.dumps(starter, indent=2), encoding="utf-8")

            r_build = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_build.returncode, 0, r_build.stdout + r_build.stderr)
            out_svg = (out / "series_a.svg").read_text(encoding="utf-8")
            self.assertIn('stroke-width="2.5"', out_svg)
            self.assertIn('rx="9"', out_svg)
            self.assertIn('font-size="13"', out_svg)
            self.assertTrue((out / "figures" / "series_a.svg").is_file())
            self.assertTrue((out / "nested" / "series_a.svg").is_file())
            self.assertTrue((out / "series-style-guide.md").is_file())
            self.assertTrue((work / "series_contact_sheet.png").is_file())

            cfg = json.loads((out / "unified-style-config.json").read_text(encoding="utf-8"))
            self.assertIn("series_a.svg", cfg["consistency_audit"]["text_clip_warnings"])

            r_ver = subprocess.run(
                [sys.executable, "-B", str(out / "verify_series_style.py"), str(out), "--input-dir", str(inp)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)
            manifest = json.loads((out / "series-manifest.json").read_text(encoding="utf-8"))
            self.assertIn("inputs/series/sample_tube.svg", manifest["inputs"])

    def test_pure_raster_inputs_recorded_and_nonblocking_default(self) -> None:
        try:
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("Install Pillow to run raster tests") from exc

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            work.mkdir()
            out.mkdir()
            ref_img = Image.new("RGB", (120, 80), "#ffffff")
            for x in range(20, 60):
                for y in range(20, 60):
                    ref_img.putpixel((x, y), (0, 114, 178))
            ref_img.save(inp / "ref.png")
            out_img = Image.new("RGB", (120, 80), "#ffffff")
            for x in range(30, 80):
                for y in range(20, 60):
                    out_img.putpixel((x, y), (0, 114, 178))
            out_img.save(out / "panel_b.png")
            # Put case.json outside input_dir to prove reference_raster still populates inputs
            case_outside = root / "case.json"
            case_outside.write_text(json.dumps({"case_id": "RASTER_V23"}), encoding="utf-8")
            spec = {
                "case_id": "RASTER_V23",
                "style_tokens": {"font_family": "DejaVu Sans", "primary_color": "#0072B2"},
                "reference_raster": "ref.png",
                "target_svgs": [],
                "delivered_figures": ["panel_b.png"],
                "image_requests": [
                    {
                        "file": "panel_b.png",
                        "reference": "ref.png",
                        "assets": [],
                        "brief": "Generate panel B matching ref.png",
                        "preserve": ["blue block"],
                    }
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            # Without --strict, even awaiting_visual_review MUST return 0 (non-blocking)
            r_nb = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "build", "--spec", str(sp), "--case", str(case_outside), "--input", str(inp), "--work", str(work), "--output", str(out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r_nb.returncode, 0, r_nb.stdout + r_nb.stderr)
            manifest = json.loads((out / "series-manifest.json").read_text(encoding="utf-8"))
            self.assertIn("ref.png", manifest["inputs"])


if __name__ == "__main__":
    unittest.main()
