#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "discussion_guard.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

class TestDiscussionHedgingPreventer(unittest.TestCase):
    def test_audit_and_pure_prose_verify(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work = root / "in", root / "work"
            inp.mkdir()
            for f in DEMO_DIR.iterdir():
                if f.is_file():
                    (inp / f.name).write_bytes(f.read_bytes())
            r1 = subprocess.run([sys.executable, str(ENGINE), "audit", "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            aud = json.loads((work / "evidence-audit.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(aud["unverified_outline_questions"]), 1)
            draft = "本研究在 5 L 反应罐中测得处理组产量提升 22.4%（95% CI: 15.0%–29.8%），副指标无统计学差异（p = 0.37）。因采用非随机分批设计，结论限于小试范围，后续将在 50 L 放大体系中验证。"
            dp = work / "draft.md"; dp.write_text(draft, encoding="utf-8")
            cp = work / "cfg.json"; cp.write_text(json.dumps({"protected_numbers": ["22.4", "0.37"], "protected_boundaries": ["非随机分批设计"]}, ensure_ascii=False), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "verify", "--draft", str(dp), "--config", str(cp), "--work", str(work), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

if __name__ == "__main__":
    unittest.main()
