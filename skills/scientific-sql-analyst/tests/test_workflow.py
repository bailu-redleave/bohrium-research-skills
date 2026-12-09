#!/usr/bin/env python3
"""Strict E2E tests for scientific-sql-analyst (both CSV mirror and real .sqlite DB)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "sql_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "sql-spec-template.json"


class TestScientificSqlAnalyst(unittest.TestCase):
    def test_strict_e2e_csv_mirror_and_reproduce_cli(self) -> None:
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

            r3 = subprocess.run([
                sys.executable, str(out / "reproduce_queries.py"),
                "--output-dir", str(out), "--input-dir", str(DEMO),
            ], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertIn("errors=0", r3.stdout)

    def test_real_readonly_sqlite_database_e2e(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            inp, work, out = td_p / "inp", td_p / "work", td_p / "out"
            inp.mkdir()
            shutil.copy2(DEMO / "sample-case.json", inp / "sample-case.json")
            # Create a real temporary SQLite DB inside temp input dir
            db_p = inp / "lab_snapshot.sqlite"
            conn = sqlite3.connect(str(db_p))
            conn.execute("CREATE TABLE samples (sample_id TEXT PRIMARY KEY, mix_group TEXT, status_code INTEGER);")
            conn.execute("CREATE TABLE measurements (meas_id TEXT PRIMARY KEY, sample_id TEXT, strength_mpa REAL, FOREIGN KEY(sample_id) REFERENCES samples(sample_id));")
            conn.executemany("INSERT INTO samples VALUES (?, ?, ?);", [("S01", "A", 1), ("S02", "A", 1), ("S03", "B", 1), ("S04", "B", 9)])
            conn.executemany("INSERT INTO measurements VALUES (?, ?, ?);", [("M01", "S01", 40.0), ("M02", "S01", 42.0), ("M03", "S02", 38.0), ("M04", "S02", None), ("M05", "S03", 50.0), ("M06", "S03", 54.0)])
            conn.commit()
            conn.close()

            r1 = subprocess.run([
                sys.executable, str(ENGINE), "init",
                "--case", str(inp / "sample-case.json"),
                "--input", str(inp), "--work", str(work), "--output", str(out),
            ], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            spec = json.loads(TEMPLATE.read_text(encoding="utf-8"))
            for q in spec["queries"]:
                q["db_label"] = "lab_snapshot.sqlite"
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

            r2 = subprocess.run([
                sys.executable, str(ENGINE), "build",
                "--spec", str(sp), "--case", str(inp / "sample-case.json"),
                "--input", str(inp), "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            r3 = subprocess.run([
                sys.executable, str(out / "reproduce_queries.py"),
                "--output-dir", str(out), "--input-dir", str(inp),
            ], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertIn("errors=0", r3.stdout)


if __name__ == "__main__":
    unittest.main()
