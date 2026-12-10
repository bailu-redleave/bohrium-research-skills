#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "term_bank_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

class TestTermBankArchitect(unittest.TestCase):
    def test_7file_contract_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            for f in DEMO_DIR.iterdir():
                if f.is_file():
                    (inp / f.name).write_bytes(f.read_bytes())
            r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            spec = {
                "case_id": "DEMO_TB01", "mode": "audit", "library_version": "1.0.0", "preserved_existing_ids": ["T01"],
                "sources": [{"source_id": "SRC01", "title": "IUPAC", "language": "en", "reading_scope": "excerpt_only", "excerpts": [{"excerpt_id": "EX01", "locator": "Sec. 2.1", "quote": "Mesopores are pores of internal width between 2 nm and 50 nm."}]}],
                "terms": [{"term_id": "T01", "zh": "介孔", "en": "mesopore", "subfield": "多孔材料吸附表征", "definition": "孔宽 2–50 nm 的孔道。", "usage_boundary": "2–50 nm", "aliases": ["中孔"], "evidence_ids": ["EV01"], "status": "collected", "status_reason": "原文定义核实"}],
                "pending": [], "evidence": [{"evidence_id": "EV01", "term_id": "T01", "source_id": "SRC01", "excerpt_id": "EX01", "quote": "Mesopores are pores of internal width between 2 nm and 50 nm.", "locator": "Sec. 2.1", "support_type": "definition", "concept_note": "IUPAC 定义"}],
                "changes": [{"change_id": "CH01", "term_id": "T01", "before": "无定义", "after": "补充 IUPAC 定义", "reason": "核验补全"}],
                "run_meta": {"network_used": False},
            }
            sp = work / "spec.json"; sp.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            rv = subprocess.run([sys.executable, str(out / "verify_term_bank.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

if __name__ == "__main__":
    unittest.main()
