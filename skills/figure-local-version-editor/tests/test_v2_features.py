#!/usr/bin/env python3
from __future__ import annotations
import sys; sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

COMP = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "zero_drift_compositor.py"

class TestZeroDriftCompositorV2(unittest.TestCase):
    def test_feathered_composite_zero_outside_drift(self) -> None:
        try:
            from PIL import Image
            import numpy as np  # noqa: F401
        except Exception:
            self.skipTest("PIL/numpy not available")
        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            base_p, edit_p, out_p, aud_p, rep_p = d/"base.png", d/"edit.png", d/"out.png", d/"audit.png", d/"rep.json"
            Image.new("RGB", (200, 160), (240, 240, 240)).save(base_p)
            Image.new("RGB", (210, 168), (50, 120, 220)).save(edit_p)  # intentionally slightly different size!
            r = subprocess.run([sys.executable, str(COMP), "composite", "--base", str(base_p), "--edited", str(edit_p), "--output", str(out_p), "--box", "50,40,120,100", "--feather", "3", "--audit-out", str(aud_p), "--report-out", str(rep_p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            rep = json.loads(rep_p.read_text(encoding="utf-8"))
            self.assertEqual(rep["outside_changed_pixels"], 0)
            self.assertGreater(rep["inside_changed_pixels"], 100)
            self.assertTrue(aud_p.is_file())

if __name__ == "__main__":
    unittest.main()
