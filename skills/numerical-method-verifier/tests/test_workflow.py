#!/usr/bin/env python3
"""Unit and end-to-end tests for numerical-method-verifier."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "repro_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE_PATH = SKILL_ROOT / "assets" / "repro-spec-template.json"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import repro_engine as re_eng


class TestNumericalMethodVerifier(unittest.TestCase):
    def test_cli_help_smoke(self) -> None:
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("init", p.stdout)
        self.assertIn("run", p.stdout)
        self.assertIn("build", p.stdout)

    def test_end_to_end_dual_solver_strict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work, out = root / "work", root / "out"

            # 1. init
            rc_i = re_eng.main([
                "init",
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR),
                "--work", str(work),
                "--output", str(out),
            ])
            self.assertEqual(rc_i, 0)
            self.assertTrue((work / "env-snapshot.json").is_file())
            self.assertTrue((work / "material-index.json").is_file())
            self.assertTrue((work / "case-brief.md").is_file())
            self.assertTrue((work / ".checkpoint_sha").is_file())
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(m_idx["candidate_scripts"]), 2)

            # 2. run both candidate solvers with 2 repeats each
            rc_r1 = re_eng.main(["run", "--script", str(DEMO_DIR / "method_rk4.py"), "--label", "method_rk4", "--repeats", "2", "--work", str(work)])
            rc_r2 = re_eng.main(["run", "--script", str(DEMO_DIR / "method_euler.py"), "--label", "method_euler", "--repeats", "2", "--work", str(work)])
            self.assertEqual(rc_r1, 0)
            self.assertEqual(rc_r2, 0)

            rcpt1 = json.loads((work / "runs" / "run_method_rk4.json").read_text(encoding="utf-8"))
            rcpt2 = json.loads((work / "runs" / "run_method_euler.json").read_text(encoding="utf-8"))
            self.assertTrue(rcpt1["deterministic"])
            self.assertTrue(rcpt2["deterministic"])
            self.assertAlmostEqual(rcpt1["extracted_metrics"]["y_final"], 0.36788, places=5)
            self.assertAlmostEqual(rcpt2["extracted_metrics"]["y_final"], 0.348678, places=5)

            # 3. build strict
            rc_b = re_eng.main([
                "build",
                "--spec", str(TEMPLATE_PATH),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR),
                "--index", str(work / "material-index.json"),
                "--work", str(work),
                "--output", str(out),
                "--strict",
            ])
            self.assertEqual(rc_b, 0)
            self.assertFalse((work / ".checkpoint_sha").exists())

            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertTrue(val["valid"])
            self.assertEqual(val["warnings"], [])
            for k, st in val["checks"].items():
                self.assertEqual(st, "PASS", f"Check failed: {k}")

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["case_id"], "SYNTHETIC_NUM_DEMO_001")
            self.assertEqual(res["status"], "answered")
            self.assertEqual(res["reproducibility_verdict"], "partially_reproducible")
            for fname in (
                "reproducibility-report.md",
                "metric-comparison.csv",
                "parameter-alignment.csv",
                "discrepancy-attribution.csv",
                "env-snapshot.json",
                "run-receipts.json",
                "reproduce_all.py",
                "validation.json",
            ):
                self.assertTrue((out / fname).is_file(), f"Missing output {fname}")
            self.assertTrue((work / "candidate-code-diff.md").is_file())
            self.assertTrue((work / "corpus-digest.md").is_file())

    def test_nonzero_script_exit_captured_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work = root / "work"
            bad_py = root / "fail_solver.py"
            bad_py.write_text("import sys; sys.stderr.write('singular matrix\\n'); sys.exit(3)\n", encoding="utf-8")
            rc = re_eng.main(["run", "--script", str(bad_py), "--label", "fail_solver", "--repeats", "1", "--work", str(work)])
            self.assertEqual(rc, 1)
            rcpt = json.loads((work / "runs" / "run_fail_solver.json").read_text(encoding="utf-8"))
            self.assertEqual(rcpt["returncode"], 3)
            self.assertFalse(rcpt["all_succeeded"])
            self.assertIn("singular matrix", rcpt["attempts"][0]["stderr_tail"])


if __name__ == "__main__":
    unittest.main()
