#!/usr/bin/env python3
"""Strict E2E tests for research-archive-governor."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "archive_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "archive-spec-template.json"


class TestResearchArchiveGovernor(unittest.TestCase):
    def test_strict_e2e_verify_and_rollback_clis(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            work, out = td_p / "work", td_p / "out"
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
                "--work", str(work), "--output", str(out), "--strict",
            ], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["counts"]["canonical"], 2)
            self.assertEqual(val["counts"]["superseded"], 1)
            self.assertEqual(val["counts"]["dedup"], 1)
            self.assertEqual(val["counts"]["quarantine"], 1)

            # Verify materialized archive SHA-256 parity and /input/ immutability
            r3 = subprocess.run([
                sys.executable, str(out / "verify_archive.py"),
                "--output-dir", str(out), "--input-dir", str(DEMO),
            ], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertIn("errors=0", r3.stdout)

            # Verify rollback dry-run CLI
            r4 = subprocess.run([
                sys.executable, str(out / "rollback_archive.py"),
                "--output-dir", str(out),
            ], capture_output=True, text=True)
            self.assertEqual(r4.returncode, 0, r4.stdout + r4.stderr)
            self.assertIn("ROLLBACK DRY-RUN", r4.stdout)

    def test_corrupt_pdf_quarantine(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            inp, work, out = td_p / "inp", td_p / "work", td_p / "out"
            shutil.copytree(DEMO, inp)
            (inp / "corrupt_scan.pdf").write_bytes(b"NOT_A_PDF")
            r1 = subprocess.run([
                sys.executable, str(ENGINE), "init",
                "--case", str(inp / "sample-case.json"),
                "--input", str(inp), "--work", str(work), "--output", str(out),
            ], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["unreadable_count"], 2)  # empty_instrument_dump.txt + corrupt_scan.pdf


if __name__ == "__main__":
    unittest.main()
