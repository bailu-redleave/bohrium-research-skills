#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "local_edit_guard.py"

class TestLocalVersionEditor(unittest.TestCase):
    def test_e2e_local_edit_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); out.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "G03_E2E"}), encoding="utf-8")
            (inp / "versions.json").write_text(json.dumps({"base_version": "v2"}), encoding="utf-8")
            try:
                from PIL import Image
                Image.new("RGB", (100, 80), (255, 255, 255)).save(inp / "current.png")
                Image.new("RGB", (100, 80), (0, 114, 178)).save(out / "figure.png")
            except Exception:
                (inp / "current.png").write_bytes(b"\x89PNG\r\n\x1a\n1234")
                (out / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\n5678")
                (out / "before_after.png").write_bytes(b"\x89PNG\r\n\x1a\n9999")
            r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            spec = {"case_id": "G03_E2E", "locked_base_image": "current.png", "base_version_label": "v2", "prior_confirmed_edits_preserved": ["R1 icon kept"], "target_edit_summary": "Updated target legend swatch", "protected_regions": ["All non-legend panels"], "edited_figure_filename": "figure.png", "composite_edit_bbox": [10, 10, 40, 40]}
            sp = work / "spec.json"; sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            rv = subprocess.run([sys.executable, str(out / "verify_local_edit.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

if __name__ == "__main__":
    unittest.main()
