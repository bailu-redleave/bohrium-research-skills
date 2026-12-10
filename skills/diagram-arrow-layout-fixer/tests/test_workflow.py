#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile, unittest

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "relation_layout_guard.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

class TestDiagramArrowLayoutFixer(unittest.TestCase):
    def test_e2e_relations_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); out.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "G02_E2E"}), encoding="utf-8")
            (inp / "relations.json").write_bytes((DEMO_DIR / "relations.json").read_bytes())
            (out / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\nTEST")
            r1 = subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            spec = {"case_id": "G02_E2E", "target_orientation": "vertical", "verified_nodes": ["A", "B", "C"], "verified_edges": [{"source": "A", "target": "C", "label": "activates"}, {"source": "B", "target": "C", "label": "modulates"}], "layout_changes_summary": "Rearranged vertically with clean spacing."}
            sp = work / "spec.json"; sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            rv = subprocess.run([sys.executable, str(out / "verify_relation_layout.py"), str(out)], capture_output=True, text=True)
            self.assertEqual(rv.returncode, 0, rv.stdout + rv.stderr)

if __name__ == "__main__":
    unittest.main()
