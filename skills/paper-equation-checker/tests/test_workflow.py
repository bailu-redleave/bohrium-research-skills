#!/usr/bin/env python3
"""Offline regression suite for paper-equation-checker."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "equation_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestPaperEquationChecker(unittest.TestCase):
    def test_cli_help_and_zero_pycache(self):
        for sub in ([], ["init"], ["verify"], ["build"]):
            self.assertEqual(_run(*sub, "--help").returncode, 0)
        self.assertEqual(list(ROOT.rglob("*.pyc")), [])

    def test_mathml_source_formulas_xml_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            (inp / "artifacts").mkdir(parents=True)
            xml_txt = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<formulas xmlns:mml="http://www.w3.org/1998/Math/MathML">'
                '  <disp-formula id="eqn-1"><label>(1)</label>'
                '    <mml:math><mml:mi>F</mml:mi><mml:mo>=</mml:mo><mml:mi>m</mml:mi><mml:mo>\u00b7</mml:mo><mml:mi>a</mml:mi></mml:math>'
                '  </disp-formula>'
                '</formulas>'
            )
            cg.write_text_lf(inp / "artifacts" / "source-formulas.xml", xml_txt)
            cg.write_json_lf(inp / "material.json", {"paragraphs": [
                {"paragraph_id": "P1", "text": "Here F is net force (N), m is mass (kg), and a is acceleration (m/s^2). For m=3 kg and a=4 m/s^2, F=12 N."}
            ]})
            case = {
                "case_id": "EQ-01",
                "output_contract": {
                    "type": "object", "additionalProperties": False,
                    "required": ["case_id", "status", "result", "claims", "uncertainties"],
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["answered", "partial", "insufficient_evidence"]},
                        "result": {"type": "object"}, "claims": {"type": "array"}, "uncertainties": {"type": "object"},
                    },
                },
            }
            cg.write_json_lf(inp / "case.json", case)
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            spec = cg.read_json_strict(wrk / "equation-spec.starter.json")
            self.assertEqual(len(spec["formulas"]), 1)
            self.assertEqual(spec["formulas"][0]["formula_id"], "eqn-1")
            for v in spec["formulas"][0]["variables"]:
                v["definition"] = f"defined {v['symbol']}"
                v["location"] = "P1"
            spec["numeric_checks"] = [{"check_id": "C1", "formula_id": "eqn-1", "expr": "m * a", "variables": {"m": 3.0, "a": 4.0}, "reported_value": 12.0}]
            spec["dimension_checks"] = [{"check_id": "D1", "formula_id": "eqn-1", "lhs_unit": "N", "rhs_unit": "kg*m/s^2"}]
            spec["claims"] = [{"kind": "verified", "statement": "F=12 N verified", "evidence": "F=12 N", "source_id": "PAPER", "location": "P1"}]
            cg.write_json_lf(wrk / "spec.json", spec)
            cg.write_text_lf(wrk / "ans.md", "Formula (1) `F = m a` verified numerically and dimensionally.")
            pb = _run("build", "--spec", str(wrk / "spec.json"), "--answer-file", str(wrk / "ans.md"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out))
            self.assertEqual(pb.returncode, 0, pb.stderr + pb.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["status"], "answered")
            self.assertEqual(res["result"]["quality_scorecard"]["numeric_consistent"], 1)
            self.assertEqual(res["result"]["quality_scorecard"]["dimension_consistent"], 1)
            self.assertFalse((wrk / ".checkpoint_sha").exists())

            # Test verify template asset directly
            pv = _run("verify", "--checks", str(ROOT / "assets" / "verify-template.json"), "--out", str(b / "vt.json"))
            self.assertEqual(pv.returncode, 0, pv.stderr)

    def test_ablation_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("5/5 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
