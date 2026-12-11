#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import csv, json, pathlib, shutil, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
ROOT_CLI = SKILL_DIR / "digitize.py"


class TestCurveDigitizer(unittest.TestCase):
    def test_standalone_copied_cli_line_and_bar_and_null_meta(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            # Copy digitize.py ALONE into an isolated dir to prove ZERO local imports!
            iso = root / "isolated"
            iso.mkdir()
            cli = iso / "digitize.py"
            shutil.copy2(ROOT_CLI, cli)

            # Build meta with null min/max (must NOT crash!) + Chinese color name + sample_points fallback
            img = root / "dummy.png"
            out = root / "out"
            meta = root / "meta.json"
            try:
                from PIL import Image, ImageDraw
                im = Image.new("RGB", (400, 300), (255, 255, 255))
                dr = ImageDraw.Draw(im)
                # 2-spine L-shaped frame: left x=50 (y=30..250), bottom y=250 (x=50..360)
                dr.line([(50, 30), (50, 250)], fill=(0, 0, 0), width=2)
                dr.line([(50, 250), (360, 250)], fill=(0, 0, 0), width=2)
                # Blue horizontal-ish diagonal line y from 0.2 to 0.8
                dr.line([(60, 206), (350, 74)], fill=(31, 119, 180), width=3)
                # Red curve y around 0.5
                dr.line([(60, 140), (350, 140)], fill=(214, 39, 40), width=3)
                im.save(img)
                has_pil = True
            except Exception:
                img.write_bytes(b"")
                has_pil = False

            meta.write_text(json.dumps({
                "title": "Test L-Spine Dual Curve",
                "x_axis": {"min": None, "max": None, "ticks": [0, 50, 100], "label": "Time (s)"},
                "y_axis": {"scale": "height_ratio", "min": None, "max": None, "label": "Relative Height"},
                "series": [
                    {"name": "BlueCurve", "color": "蓝色", "type": "line", "sample_points": [[0, 0.2], [100, 0.8]]},
                    {"name": "RedCurve", "color": "红色", "type": "line", "sample_points": [[0, 0.5], [100, 0.5]]},
                ],
            }), encoding="utf-8")

            r = subprocess.run([sys.executable, str(cli), str(img), str(meta), str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)

            rows = list(csv.reader((out / "data.csv").read_text(encoding="utf-8").splitlines()))
            self.assertEqual(rows[0], ["series", "x", "y"])
            s_names = {row[0] for row in rows[1:]}
            self.assertEqual(s_names, {"BlueCurve", "RedCurve"})
            if has_pil:
                red_ys = [float(row[2]) for row in rows[1:] if row[0] == "RedCurve"]
                mean_red = sum(red_ys) / len(red_ys)
                self.assertAlmostEqual(mean_red, 0.5, delta=0.08)

            rv = subprocess.run([sys.executable, str(out / "verify_digitize.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stderr)


if __name__ == "__main__":
    unittest.main()
