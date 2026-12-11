#!/usr/bin/env python3
"""End-to-end unit tests for experimental-plan-architect (v1.0.1)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "plan_gen_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
BENCH_DIR = SKILL_ROOT / "benchmarks"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from run_ablation import _make_clean_spec


class TestExperimentalPlanArchitect(unittest.TestCase):
    def test_end_to_end_strict_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix="plan_arch_test_") as td:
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
            self.assertTrue((work / "plan-spec.starter.json").exists())

            spec = _make_clean_spec()
            spec_path = work / "plan-spec.json"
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
            self.assertAlmostEqual(val["computed_total_cost"], 945.0, places=3)
            self.assertAlmostEqual(val["computed_total_hours"], 14.0, places=3)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "answered")
            self.assertEqual(res["plan_version"], "v2_refined")

            # Standalone verification CLI
            r_ver = subprocess.run([
                sys.executable, str(out / "verify_plan_design.py"),
                "--output-dir", str(out),
                "--input-dir", str(DEMO_DIR),
            ], capture_output=True, text=True, check=False)
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)
            self.assertIn("errors=0", r_ver.stdout)


if __name__ == "__main__":
    unittest.main()
