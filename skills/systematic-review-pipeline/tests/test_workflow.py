#!/usr/bin/env python3
"""Strict E2E tests for systematic-review-pipeline."""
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
ENGINE = ROOT / "scripts" / "prisma_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "prisma-spec-template.json"


class TestSystematicReviewPipeline(unittest.TestCase):
    def test_strict_e2e_and_verify_prisma_cli(self) -> None:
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
            self.assertEqual(val["prisma_flow_counts"]["included_final"], 2)

            r3 = subprocess.run([sys.executable, str(out / "verify_prisma.py")], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertIn("errors=0", r3.stdout)

    def test_corrupt_pdf_quarantine(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            inp, work, out = td_p / "inp", td_p / "work", td_p / "out"
            shutil.copytree(DEMO, inp)
            (inp / "corrupt.pdf").write_bytes(b"BROKEN_PDF")
            r1 = subprocess.run([
                sys.executable, str(ENGINE), "init",
                "--case", str(inp / "sample-case.json"),
                "--input", str(inp), "--work", str(work), "--output", str(out),
            ], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(idx["unreadable_files"]), 1)


if __name__ == "__main__":
    unittest.main()
