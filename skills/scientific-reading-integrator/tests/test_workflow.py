#!/usr/bin/env python3
"""Strict E2E tests for evidence-linked-paper-qa."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "qa_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "qa-spec-template.json"


class TestEvidenceLinkedPaperQA(unittest.TestCase):
    def test_strict_e2e_dual_output_and_verify_qa_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            work, out = td_p / "work", td_p / "out"
            legacy_out = td_p / "answers.json"
            r1 = subprocess.run([
                sys.executable, str(ENGINE), "init",
                "--case", str(DEMO / "sample-case.json"),
                "--input", str(DEMO), "--work", str(work), "--output", str(out),
            ], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)

            r2 = subprocess.run([
                sys.executable, str(ENGINE), "build",
                "--spec", str(TEMPLATE),
                "--case", str(DEMO / "sample-case.json"),
                "--input", str(DEMO), "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out),
                "--legacy-answers-out", str(legacy_out), "--strict",
            ], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertTrue(legacy_out.is_file())
            self.assertEqual((out / "result.json").read_bytes(), legacy_out.read_bytes())

            r3 = subprocess.run([sys.executable, str(out / "verify_qa.py")], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertIn("errors=0", r3.stdout)


if __name__ == "__main__":
    unittest.main()
