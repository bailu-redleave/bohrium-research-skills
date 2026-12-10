#!/usr/bin/env python3
"""End-to-end verification tests for scientific-code-runner (v1.0.0)."""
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

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "code_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestScientificCodeRunner(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ENGINE)] + args,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_e2e_init_run_build_sqlite_and_reproduce(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)

            # Create a real temporary SQLite DB and an unreadable empty file inside temp input
            db_path = in_dir / "lab_measurements.sqlite"
            conn = sqlite3.connect(str(db_path))
            conn.execute("CREATE TABLE batches (batch_id TEXT, n_samples INTEGER, mean_mpa REAL);")
            conn.execute("INSERT INTO batches VALUES ('A', 2, 35.25), ('B', 3, 42.0);")
            conn.commit()
            conn.close()
            (in_dir / "empty_log.csv").write_text("", encoding="utf-8")

            # 1. init
            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            self.assertTrue((work / "env-snapshot.json").is_file())
            self.assertTrue((work / "data-schema.md").is_file())
            self.assertTrue((work / "corpus-digest.md").is_file())
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(m_idx["sqlite_profiles"]), 1)
            self.assertEqual(m_idx["sqlite_profiles"][0]["tables"][0]["row_count"], 2)
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            # Verify read-only open('/input/...') comment + code does NOT false-trigger hygiene
            script_p = work / "analysis.py"
            script_txt = (in_dir / "sample_analysis.py").read_text(encoding="utf-8")
            script_txt += "\n# Never use .fillna(0) on missing values; reading '/input/dataset.csv' is safe\n"
            script_txt += "def _read_only_helper():\n    return \"open('/input/dataset.csv', 'r')\"\n"
            script_p.write_text(script_txt, encoding="utf-8")

            # 2. run (repeats=2 determinism check)
            r_run = self._cli([
                "run", "--script", str(script_p), "--label", "main_analysis", "--repeats", "2", "--seed", "42",
                "--args", f"--input {in_dir / 'dataset.csv'} --out {out / 'summary.csv'}",
                "--work", str(work),
            ])
            self.assertEqual(r_run.returncode, 0, r_run.stdout + r_run.stderr)
            rcpt = json.loads((work / "runs" / "run_main_analysis.json").read_text(encoding="utf-8"))
            self.assertTrue(rcpt["all_succeeded"])
            self.assertTrue(rcpt["deterministic"])
            self.assertAlmostEqual(rcpt["extracted_metrics"]["overall_mean_mpa"], 39.3, places=4)

            # 3. build --strict
            ans_p = work / "answer.md"
            ans_p.write_text("Computed overall_mean_mpa=39.3 read-only. No claim that Lin approved these new cases is made.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_CODE_RUNNER_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Read-only analysis on synthetic fixture; no claim that Lin approved these new cases is made.",
                "executive_summary": "Verified overall_mean_mpa=39.3 across 5 valid rows after deduplicating 1 exact duplicate and excluding 2 sentinel entries.",
                "executed_scripts": [
                    {
                        "run_id": "main_analysis",
                        "script_path": str(script_p),
                        "purpose": "Deduplicate, exclude missing sentinels, and compute group means.",
                        "seed": 42,
                        "missing_value_policy": "Exclude NA and -999.",
                        "duplicate_policy": "Deduplicate exact repeated rows.",
                        "statistical_assumptions_checked": [],
                        "verified_metrics": [
                            {"metric": "overall_mean_mpa", "expected_value": 39.3},
                            {"metric": "group_a_mean_mpa", "expected_value": 35.25},
                            {"metric": "group_b_mean_mpa", "expected_value": 42.0},
                        ],
                    }
                ],
                "row_accounting": [
                    {"dataset": "dataset.csv", "rows_raw": 8, "rows_dropped_or_dedup": 3, "rows_analyzed": 5}
                ],
                "exceptions": [
                    {"source_rel": "empty_log.csv", "issue": "empty_file", "impact": "Quarantined; excluded from analysis."}
                ],
                "uncertainties": ["Synthetic demonstration data only."],
                "change_log": ["Ran init, run (repeats=2), and build --strict."],
                "contract_fields": {},
            }
            spec_p = work / "code-spec.json"
            spec_p.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(spec_p), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertTrue((out / "reproduce_analysis.py").is_file())
            self.assertTrue((out / "operations-log.json").is_file())
            self.assertTrue((out / "analysis_scripts" / "analysis.py").is_file())

            # 4. Run standalone reproduce_analysis.py --input-dir --rerun
            r_rep = subprocess.run(
                [sys.executable, str(out / "reproduce_analysis.py"), "--output-dir", str(out), "--input-dir", str(in_dir), "--rerun"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_rep.returncode, 0, r_rep.stdout + r_rep.stderr)

    def test_unnegated_overclaim_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            script_p = work / "analysis.py"
            shutil.copy2(in_dir / "sample_analysis.py", script_p)
            self._cli([
                "run", "--script", str(script_p), "--label", "main_analysis", "--repeats", "2", "--seed", "42",
                "--args", f"--input {in_dir / 'dataset.csv'} --out {out / 'summary.csv'}",
                "--work", str(work),
            ])
            spec = {
                "case_id": "DEMO_CODE_RUNNER_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Read-only.",
                "executive_summary": "Lin approved these new cases with overall_mean_mpa=39.3.",
                "executed_scripts": [
                    {
                        "run_id": "main_analysis",
                        "script_path": str(script_p),
                        "seed": 42,
                        "verified_metrics": [{"metric": "overall_mean_mpa", "expected_value": 39.3}],
                    }
                ],
                "row_accounting": [{"dataset": "dataset.csv", "rows_raw": 8, "rows_dropped_or_dedup": 3, "rows_analyzed": 5}],
                "exceptions": [],
                "uncertainties": [],
                "change_log": [],
                "contract_fields": {},
            }
            spec_p = work / "code-spec.json"
            spec_p.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r_bld = self._cli([
                "build", "--spec", str(spec_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 1)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["checks"]["no_overclaim_guard"], "WARN")


if __name__ == "__main__":
    unittest.main()
