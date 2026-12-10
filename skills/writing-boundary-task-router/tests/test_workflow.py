#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "boundary_guard.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

class TestBoundaryRouter(unittest.TestCase):
    def test_multi_turn_mode_switching(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work = root / "in", root / "work"
            inp.mkdir()
            for f in DEMO_DIR.iterdir():
                if f.is_file():
                    (inp / f.name).write_bytes(f.read_bytes())
            for req, exp_mode in [
                ("请完整原样摘录 P01", "verbatim_extract"),
                ("只译文：请将 P01 译成英文", "translation_only"),
                ("帮我处理一下", "ambiguous_clarify"),
            ]:
                r = subprocess.run([sys.executable, str(ENGINE), "inspect", "--input", str(inp), "--work", str(work), "--request-text", req], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0)
                tb = json.loads((work / "turn-boundary.json").read_text(encoding="utf-8"))
                self.assertEqual(tb["detected_task_mode"], exp_mode)
                self.assertTrue(tb["reset_prior_turn_rules"])

if __name__ == "__main__":
    unittest.main()
