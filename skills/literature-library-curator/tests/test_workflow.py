#!/usr/bin/env python3
"""Unit, idempotency, and rollback tests for literature-library-curator."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "curator_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE_PATH = SKILL_ROOT / "assets" / "curator-plan-template.json"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import curator_engine as ce


class TestLiteratureLibraryCurator(unittest.TestCase):
    def test_cli_help_smoke(self) -> None:
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("init", p.stdout)
        self.assertIn("build", p.stdout)

    def test_end_to_end_materialization_idempotency_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work, out = root / "work", root / "out"
            self.assertEqual(ce.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / ".checkpoint_sha").is_file())
            inv = json.loads((work / "library-inventory.json").read_text(encoding="utf-8"))
            self.assertEqual(inv["file_count"], 4)
            self.assertEqual(len(inv["exact_duplicate_groups"]), 1)
            self.assertIn("corrupt_empty.txt", inv["unreadable_or_scan_files"])

            # First strict build
            self.assertEqual(ce.main([
                "build", "--spec", str(TEMPLATE_PATH),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR), "--index", str(work / "library-inventory.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ]), 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertTrue(val["valid"])
            self.assertEqual(val["warnings"], [])
            ops1 = json.loads((out / "operations-log.json").read_text(encoding="utf-8"))["operations"]
            self.assertEqual(len(ops1), 4)
            for op in ops1:
                self.assertTrue((out / op["dest_rel"]).is_file())
            self.assertTrue((work / "corpus-digest.md").is_file())
            self.assertTrue((out / "library-index.json").is_file())
            self.assertTrue((out / "directory-tree.txt").is_file())

            # Second strict build -> exact idempotency check
            self.assertEqual(ce.main([
                "build", "--spec", str(TEMPLATE_PATH),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR), "--index", str(work / "library-inventory.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ]), 0)
            ops2 = json.loads((out / "operations-log.json").read_text(encoding="utf-8"))["operations"]
            self.assertEqual(ops1, ops2)

            # Verify rollback.py dry-run and --execute
            rb_dry = subprocess.run([sys.executable, str(out / "rollback.py")], capture_output=True, text=True, check=False)
            self.assertEqual(rb_dry.returncode, 0)
            self.assertIn("verified=4, removed=0", rb_dry.stdout)

            rb_exec = subprocess.run([sys.executable, str(out / "rollback.py"), "--execute"], capture_output=True, text=True, check=False)
            self.assertEqual(rb_exec.returncode, 0)
            self.assertIn("verified=4, removed=4", rb_exec.stdout)
            for op in ops1:
                self.assertFalse((out / op["dest_rel"]).exists())

    def test_corrupt_pdf_header_detected_in_tempdir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "PDF-CORRUPT-01"}), encoding="utf-8")
            (inp / "broken.pdf").write_bytes(b"NOT_A_REAL_PDF_HEADER")
            self.assertEqual(ce.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
            inv = json.loads((work / "library-inventory.json").read_text(encoding="utf-8"))
            self.assertEqual(inv["files"][0]["quarantine_reason"], "corrupt_pdf_header")
            self.assertFalse(inv["files"][0]["readable"])


if __name__ == "__main__":
    unittest.main()
