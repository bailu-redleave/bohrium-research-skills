#!/usr/bin/env python3
"""Unit, retrieval CLI, and end-to-end tests for annotation-knowledge-vault."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "annot_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE_PATH = SKILL_ROOT / "assets" / "vault-spec-template.json"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import annot_engine as ae


class TestAnnotationKnowledgeVault(unittest.TestCase):
    def test_cli_help_smoke(self) -> None:
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("init", p.stdout)
        self.assertIn("build", p.stdout)

    def test_end_to_end_strict_and_live_search_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work, out = root / "work", root / "out"
            self.assertEqual(ae.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / ".checkpoint_sha").is_file())
            self.assertTrue((work / "corpus-digest.md").is_file())
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(idx["raw_annotations"]), 2)

            self.assertEqual(ae.main([
                "build", "--spec", str(TEMPLATE_PATH),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ]), 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertTrue(val["valid"])
            self.assertEqual(val["warnings"], [])

            # Test live generated search_vault.py CLI
            q_run = subprocess.run(
                [sys.executable, str(out / "search_vault.py"), "--tag", "annealing", "--entity", "450 C"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(q_run.returncode, 0)
            q_res = json.loads(q_run.stdout)
            self.assertEqual(q_res["hits_count"], 1)
            self.assertEqual(q_res["hits"][0]["note_id"], "N01")


if __name__ == "__main__":
    unittest.main()
