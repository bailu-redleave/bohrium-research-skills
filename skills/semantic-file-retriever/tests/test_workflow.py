#!/usr/bin/env python3
"""Unit, hard-filter CLI, and end-to-end tests for semantic-file-retriever."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "search_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE_PATH = SKILL_ROOT / "assets" / "search-spec-template.json"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import search_engine as se


class TestSemanticFileRetriever(unittest.TestCase):
    def test_cli_help_smoke(self) -> None:
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("init", p.stdout)
        self.assertIn("build", p.stdout)

    def test_end_to_end_strict_and_live_search_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work, out = root / "work", root / "out"
            self.assertEqual(se.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / ".checkpoint_sha").is_file())
            self.assertTrue((work / "corpus-digest.md").is_file())
            self.assertEqual(se.main([
                "build", "--spec", str(TEMPLATE_PATH),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ]), 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertTrue(val["valid"])
            self.assertEqual(val["warnings"], [])

            # Test live generated search_files.py CLI with hard filters
            q_hit = subprocess.run([sys.executable, str(out / "search_files.py"), "--year", "2024", "--version", "v2", "--query", "PBS"], capture_output=True, text=True, check=False)
            self.assertEqual(q_hit.returncode, 0)
            self.assertEqual(json.loads(q_hit.stdout)["hits_count"], 1)

            q_miss = subprocess.run([sys.executable, str(out / "search_files.py"), "--year", "2020"], capture_output=True, text=True, check=False)
            self.assertEqual(q_miss.returncode, 0)
            self.assertEqual(json.loads(q_miss.stdout)["hits_count"], 0)


if __name__ == "__main__":
    unittest.main()
