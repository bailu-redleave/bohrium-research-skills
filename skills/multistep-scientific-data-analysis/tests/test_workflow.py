#!/usr/bin/env python3
"""Offline regression suite for multistep-scientific-data-analysis."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "pipeline_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestMultistepDataAnalysis(unittest.TestCase):
    def test_cli_help_and_zero_pycache(self):
        for sub in ([], ["init"], ["run"]):
            self.assertEqual(_run(*sub, "--help").returncode, 0)
        self.assertEqual(list(ROOT.rglob("*.pyc")), [])

    def test_csv_3group_anova_ols_svg_and_strict_schema(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            lines = ["grp,x,y", "g1,1,10.2", "g1,2,11.5", "g1,3,12.1", "g1,4,NA",
                     "g2,1,20.0", "g2,2,21.2", "g2,3,22.4", "g2,4,23.1",
                     "g3,1,30.5", "g3,2,31.0", "g3,3,32.2", "g3,4,33.0"]
            cg.write_text_lf(inp / "data.csv", "\n".join(lines))
            case = {
                "case_id": "DA-01",
                "output_contract": {
                    "type": "object", "additionalProperties": False,
                    "required": ["case_id", "status", "result", "claims", "uncertainties"],
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["answered", "partial", "input_error"]},
                        "result": {"type": "object"}, "claims": {"type": "array"}, "uncertainties": {"type": "object"},
                    },
                },
            }
            cg.write_json_lf(inp / "case.json", case)
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            spec = {
                "case_id": "DA-01",
                "primary_source": {"type": "file", "file": "data.csv"},
                "cleaning_steps": [{"op": "impute_median", "columns": ["y"]}],
                "analyses": [
                    {"id": "DESC", "type": "describe", "columns": ["y"]},
                    {"id": "A3G", "type": "group_compare", "group_col": "grp", "value_col": "y"},
                    {"id": "REG", "type": "ols_regression", "y_col": "y", "x_cols": ["x"]},
                ],
            }
            cg.write_json_lf(wrk / "spec.json", spec)
            cg.write_text_lf(wrk / "rep.md", "Clean n={{n_rows_clean}}, eta2={{A3G.eta_squared}}, R2={{REG.r2}}.")
            pr = _run("run", "--spec", str(wrk / "spec.json"), "--report-template", str(wrk / "rep.md"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out))
            self.assertEqual(pr.returncode, 0, pr.stderr + pr.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["status"], "answered")
            self.assertTrue((out / "chart_A3G.svg").is_file())
            self.assertTrue((out / "cleaning-ledger.csv").is_file())
            self.assertIn("Clean n=12", res["result"]["answer_markdown"])
            self.assertFalse((wrk / ".checkpoint_sha").exists())

    def test_ablation_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("5/5 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
