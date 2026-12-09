#!/usr/bin/env python3
"""Strict E2E tests for literature-screening-ranker."""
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
ENGINE = ROOT / "scripts" / "rank_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "rank-spec-template.json"


class TestLiteratureScreeningRanker(unittest.TestCase):
    def test_strict_e2e_and_verify_ranking_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            work, out = td_p / "work", td_p / "out"
            r1 = subprocess.run([
                sys.executable, str(ENGINE), "init",
                "--case", str(DEMO / "sample-case.json"),
                "--input", str(DEMO), "--work", str(work), "--output", str(out),
            ], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertTrue((work / "corpus-digest.md").exists())
            self.assertTrue((out / "result.json").exists())

            ans = work / "answer.md"
            ans.write_text("# Screening Summary\nFinite snapshot only; neither live database search nor fabricated human review is claimed.\n", encoding="utf-8")

            r2 = subprocess.run([
                sys.executable, str(ENGINE), "build",
                "--spec", str(TEMPLATE), "--answer-file", str(ans),
                "--case", str(DEMO / "sample-case.json"),
                "--input", str(DEMO), "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["counts"]["total"], 6)
            self.assertEqual(val["counts"]["include"], 3)
            self.assertEqual(val["counts"]["duplicates_superseded"], 1)

            # Verify tie-break order: REC-01 (#1), REC-03 (#2, 2023), REC-04 (#3, 2022)
            ranked = json.loads((out / "ranked-screening.json").read_text(encoding="utf-8"))
            order = [r["record_id"] for r in ranked["records"]]
            self.assertEqual(order[:3], ["REC-01", "REC-03", "REC-04"])
            self.assertTrue(ranked["records"][2]["tie_break_reason"])

            # Verify standalone verify_ranking.py CLI executes cleanly with rc=0
            r3 = subprocess.run([sys.executable, str(out / "verify_ranking.py"), "--top-k", "3"], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertIn("errors=0", r3.stdout)

    def test_corrupt_pdf_quarantine(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            inp, work, out = td_p / "inp", td_p / "work", td_p / "out"
            shutil.copytree(DEMO, inp)
            (inp / "corrupt_scan.pdf").write_bytes(b"NOT_A_REAL_PDF_BYTES")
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
