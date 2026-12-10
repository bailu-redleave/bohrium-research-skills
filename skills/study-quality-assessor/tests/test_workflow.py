#!/usr/bin/env python3
"""End-to-end unit tests for study-quality-assessor (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "quality_eval_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
BENCH_DIR = SKILL_ROOT / "benchmarks"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from run_ablation import _make_clean_spec


class TestStudyQualityAssessor(unittest.TestCase):
    def test_end_to_end_strict_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix="study_quality_test_") as td:
            tmp = pathlib.Path(td)
            work = tmp / "work"
            out = tmp / "out"

            r_init = subprocess.run([
                sys.executable, str(ENGINE), "init",
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR),
                "--work", str(work),
                "--output", str(out),
            ], capture_output=True, text=True, check=False)
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            self.assertTrue((work / "corpus-digest.md").exists())
            self.assertTrue((work / "inputs-inventory.csv").exists())
            self.assertTrue((work / "appraisal-spec.starter.json").exists())

            spec = _make_clean_spec()
            spec_path = work / "appraisal-spec.json"
            spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_build = subprocess.run([
                sys.executable, str(ENGINE), "build",
                "--spec", str(spec_path),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR),
                "--index", str(work / "material-index.json"),
                "--work", str(work),
                "--output", str(out),
                "--strict",
            ], capture_output=True, text=True, check=False)
            self.assertEqual(r_build.returncode, 0, r_build.stdout + r_build.stderr)

            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS")
            self.assertEqual(val["studies_count"], 2)
            self.assertEqual(val["items_count"], 8)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "answered")
            grades = {g["study_id"]: g["computed_overall_grade"] for g in res["study_grades"]}
            self.assertEqual(grades["STD_01"], "low")
            self.assertEqual(grades["STD_02"], "abstained_insufficient_evidence")

            # Standalone verification CLI
            r_ver = subprocess.run([
                sys.executable, str(out / "verify_study_quality.py"),
                "--output-dir", str(out),
                "--input-dir", str(DEMO_DIR),
            ], capture_output=True, text=True, check=False)
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)
            self.assertIn("errors=0", r_ver.stdout)


if __name__ == "__main__":
    unittest.main()
