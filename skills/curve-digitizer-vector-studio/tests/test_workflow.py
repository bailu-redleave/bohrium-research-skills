#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "digitize.py"
DEMO_META = SKILL_DIR / "examples" / "minimal-demo" / "meta.json"

class TestCurveDigitizer(unittest.TestCase):
    def test_cli_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            out = root / "out"
            img_p = root / "test_curve.png"
            # If PIL is installed, draw a real synthetic PNG curve to test actual pixel extraction!
            try:
                from PIL import Image, ImageDraw
                im = Image.new("RGB", (400, 300), (255, 255, 255))
                dr = ImageDraw.Draw(im)
                dr.rectangle([50, 30, 360, 250], outline=(0, 0, 0), width=2)
                dr.line([(60, 220), (200, 140), (350, 60)], fill=(0, 114, 178), width=4)
                im.save(img_p)
            except Exception:
                pass
            r = subprocess.run([sys.executable, str(ENGINE), str(img_p), str(DEMO_META), str(out)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            rv = subprocess.run([sys.executable, str(out / "verify_digitize.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

if __name__ == "__main__":
    unittest.main()
