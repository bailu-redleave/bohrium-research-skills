#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "hedging_audit_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

class TestDefensiveHedgingCleaner(unittest.TestCase):
    def test_e2e_clean_and_no_edit_needed(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            for f in DEMO_DIR.iterdir():
                if f.is_file():
                    (inp / f.name).write_bytes(f.read_bytes())
            r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "sample-case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(idx["candidate_hedges_count"], 1)
            self.assertGreaterEqual(idx["boundary_cues_count"], 1)

            spec = {
                "case_id": "DEMO_HD01",
                "no_edit_needed": False,
                "revised_text": "本组处理后产量提升 18.5%（95% CI: 12.1%–24.9%）。本研究为非随机观察设计，且副产物指标无统计学差异（p = 0.42）。[锁定段：伦理批件编号 IRB-2026-09]。",
                "protected_numbers": ["18.5", "12.1", "24.9", "0.42"],
                "protected_boundaries": ["本研究为非随机观察设计", "副产物指标无统计学差异（p = 0.42）"],
                "locked_spans": ["[锁定段：伦理批件编号 IRB-2026-09]"],
                "major_edits": [{"edit_id": "ED01", "hedge_category": "strawman_then_deny", "original_excerpt": "但当然不能断言在所有条件下均成立，且可能还存在其他未测因素，因此结果仅供参考", "revised_excerpt": "[REMOVED]", "material_basis": "无研究记录支撑的冗余防御性退让。"}],
                "uncertainties": [],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "sample-case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            rv = subprocess.run([sys.executable, str(out / "verify_hedging_clean.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

            # Also verify no_edit_needed=True passes cleanly
            spec2 = {**spec, "no_edit_needed": True, "major_edits": []}
            sp2 = work / "spec2.json"
            sp2.write_text(json.dumps(spec2, ensure_ascii=False), encoding="utf-8")
            r3 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp2), "--case", str(inp / "sample-case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(root / "out2"), "--strict"], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)

if __name__ == "__main__":
    unittest.main()
