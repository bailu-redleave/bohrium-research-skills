#!/usr/bin/env python3
"""Unit and end-to-end tests for versioned-kb-qa."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "kb_qa_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE_PATH = SKILL_ROOT / "assets" / "qa-spec-template.json"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import kb_qa_engine as ke


class TestVersionedKbQa(unittest.TestCase):
    def test_cli_help_smoke(self) -> None:
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("init", p.stdout)
        self.assertIn("build", p.stdout)

    def test_end_to_end_strict_demo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work, out = root / "work", root / "out"
            self.assertEqual(ke.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / ".checkpoint_sha").is_file())
            self.assertTrue((work / "corpus-digest.md").is_file())
            self.assertEqual(ke.main([
                "build", "--spec", str(TEMPLATE_PATH),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ]), 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertTrue(val["valid"])
            self.assertEqual(val["warnings"], [])
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["case_id"], "SYNTHETIC_KBQA_DEMO_001")
            self.assertEqual(res["status"], "answered")
            for fn in ("kb-qa-report.md", "citations-matrix.csv", "file-version-inventory.csv", "kb-index.json", "validation.json"):
                self.assertTrue((out / fn).is_file())


if __name__ == "__main__":
    unittest.main()
