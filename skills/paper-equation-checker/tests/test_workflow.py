#!/usr/bin/env python3
"""Offline regression suite for paper-equation-checker v2.0.0."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import math
import pathlib
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "equation_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg
import equation_engine as ee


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
            self.assertTrue((wrk / ".checkpoint_sha").is_file())
            spec = cg.read_json_strict(wrk / "equation-spec.starter.json")
            self.assertEqual(len(spec["formulas"]), 1)
            self.assertEqual(spec["formulas"][0]["formula_id"], "eqn-1")
            for v in spec["formulas"][0]["variables"]:
                v["definition"] = f"defined {v['symbol']}"
                v["definition_origin"] = "author_defined"
                v["location"] = "P1"
            spec["numeric_checks"] = [{"check_id": "C1", "formula_id": "eqn-1", "expr": "m * a", "variables": {"m": 3.0, "a": 4.0}, "reported_value": 12.0}]
            spec["dimension_checks"] = [{"check_id": "D1", "formula_id": "eqn-1", "lhs_unit": "N", "rhs_unit": "kg\u00b7m\u00b7s\u207b\u00b2"}]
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
            self.assertTrue((out / "formulas-catalog.csv").is_file())
            self.assertTrue((out / "dimension-checks.csv").is_file())
            self.assertTrue((out / "reproduce_checks.py").is_file())

            pv = _run("verify", "--checks", str(ROOT / "assets" / "verify-template.json"), "--out", str(b / "vt.json"))
            self.assertEqual(pv.returncode, 0, pv.stderr)

    def test_mtable_piecewise_and_mmultiscripts_no_crash(self):
        xml_mat = (
            '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">'
            '<mml:mtable><mml:mlabeledtr><mml:mtd><mml:mtext>(1)</mml:mtext></mml:mtd>'
            '<mml:mtd><mml:mi>x</mml:mi></mml:mtd><mml:mtd><mml:mi>y</mml:mi></mml:mtd></mml:mlabeledtr></mml:mtable>'
            '</mml:math>'
        )
        t_mat = ee.mathml_to_latex(ET.fromstring(xml_mat))
        self.assertIn(r"\begin{matrix}", t_mat)
        self.assertIn("x & y", t_mat)

        xml_cases = (
            '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">'
            '<mml:mrow><mml:mo>{</mml:mo><mml:mtable>'
            '<mml:mtr><mml:mtd><mml:mn>1</mml:mn></mml:mtd><mml:mtd><mml:mi>t</mml:mi></mml:mtd></mml:mtr>'
            '</mml:mtable></mml:mrow></mml:math>'
        )
        self.assertIn(r"\begin{cases}", ee.mathml_to_latex(ET.fromstring(xml_cases)))

        xml_multi = (
            '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">'
            '<mml:mmultiscripts><mml:mi>U</mml:mi><mml:none/><mml:mo>+</mml:mo>'
            '<mml:mprescripts/><mml:mn>92</mml:mn><mml:mn>235</mml:mn></mml:mmultiscripts></mml:math>'
        )
        t_u = ee.mathml_to_latex(ET.fromstring(xml_multi))
        self.assertIn("_{92}^{235}", t_u)
        self.assertIn("^{+}", t_u)

    def test_jats_publisher_xml_context_tables_texmath_and_xref(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            (inp / "artifacts").mkdir(parents=True)
            cg.write_text_lf(
                inp / "artifacts" / "source-formulas.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<formulas xmlns:mml="http://www.w3.org/1998/Math/MathML">'
                '<disp-formula id="e1"><label>(1)</label><mml:math><mml:mi>y</mml:mi><mml:mo>=</mml:mo><mml:mi>m</mml:mi><mml:mi>x</mml:mi></mml:math></disp-formula>'
                '</formulas>',
            )
            cg.write_text_lf(
                inp / "artifacts" / "publisher-source.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<article xmlns:mml="http://www.w3.org/1998/Math/MathML"><body><sec><title>Theory</title>'
                '<p id="sec-p1">Let <disp-formula id="e1"><label>(1)</label>'
                '<mml:math><mml:mi>y</mml:mi><mml:mo>=</mml:mo><mml:mi>m</mml:mi><mml:mi>x</mml:mi></mml:math>'
                '</disp-formula> where m denotes the slope parameter.</p>'
                '<p id="sec-p2">Substituting <xref ref-type="disp-formula" rid="e1">Eq. 1</xref> gives '
                '<disp-formula id="e2"><label>(2)</label><alternatives><tex-math>z = y + c</tex-math></alternatives></disp-formula>.</p>'
                '<table-wrap id="tw1"><caption><p>Parameters</p></caption><table><tr><th>m</th><th>3.5</th></tr></table></table-wrap>'
                '</sec><back><ref-list><ref><p>Reference entry that must be skipped.</p></ref></ref-list></back></body></article>',
            )
            cg.write_json_lf(inp / "case.json", {"case_id": "JATS-01"})
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            idx = cg.read_json_strict(wrk / "material-index.json")
            self.assertEqual(idx["xml_formula_count"], 2)
            self.assertIn("e1", idx["xref_graph"].get("e2", []))
            pids = {u["paragraph_id"] for u in idx["units"]}
            self.assertIn("sec-p1", pids)
            self.assertIn("tw1", pids)
            self.assertFalse(any("must be skipped" in u["text"] for u in idx["units"]))
            f_e1 = next(f for f in idx["formulas"] if f["formula_id"] == "e1")
            self.assertIn("slope parameter", f_e1["context_snippet"])
            self.assertIn("m", f_e1["variable_hints"])

    def test_symbol_overloading_and_factor_diagnosis(self):
        confs = ee.detect_symbol_conflicts([
            {"formula_id": "f1", "symbol": "k", "definition": "rate constant", "unit": "s^-1"},
            {"formula_id": "f2", "symbol": "k", "definition": "thermal energy constant", "unit": "J/K"},
        ])
        self.assertTrue(any(c["kind"] == "unit_dimension_conflict" for c in confs))
        c_2pi = ee._evaluate_numeric_check({"check_id": "w", "expr": "2*pi*f", "variables": {"f": 5.0}, "reported_value": 5.0})
        self.assertEqual(c_2pi["status"], "mismatch_constant_factor")
        c_ln = ee._evaluate_numeric_check({"check_id": "l", "expr": "ln(x)", "variables": {"x": 1000.0}, "reported_value": math.log10(1000.0)})
        self.assertEqual(c_ln["status"], "mismatch_constant_factor")
        c_pm = ee._evaluate_numeric_check({"check_id": "pm", "expr": "a+b", "variables": {"a": "3.2 +/- 0.1", "b": 1.0}, "reported_value": 4.2})
        self.assertEqual(c_pm["status"], "eval_error")

    def test_reproduce_checks_py_actually_runs(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_json_lf(inp / "case.json", {"case_id": "REP-01"})
            cg.write_json_lf(wrk / "spec.json", {
                "case_id": "REP-01", "status": "partial", "formulas": [],
                "numeric_checks": [
                    {"check_id": "C1", "expr": "sqrt(a^2 + b^2)", "variables": {"a": 3, "b": 4}, "reported_value": 5.0},
                    {"check_id": "C2", "expr": "x * y", "variables": {"x": 2, "y": None}, "reported_value": 4.0},
                ],
                "dimension_checks": [{"check_id": "D1", "lhs_unit": "kJ/mol", "rhs_unit": "J/mol"}],
                "claims": [],
            })
            pb = _run("build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out))
            self.assertEqual(pb.returncode, 0, pb.stderr + pb.stdout)
            pr = subprocess.run([sys.executable, "-B", str(out / "reproduce_checks.py")], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(pr.returncode, 0, pr.stderr)
            self.assertIn("[REPRO-OK] C1", pr.stdout)
            self.assertIn("[SKIP-MISSING] C2", pr.stdout)

    def test_minimal_demo_fixture_runs_end_to_end(self):
        demo = ROOT / "examples" / "minimal-demo"
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            wrk, out = b / "wk", b / "out"
            pi = _run("init", "--case", str(demo / "sample-case.json"), "--input", str(demo), "--work", str(wrk), "--output", str(out))
            self.assertEqual(pi.returncode, 0, pi.stderr + pi.stdout)
            pb = _run("build", "--spec", str(wrk / "equation-spec.starter.json"), "--case", str(demo / "sample-case.json"), "--work", str(wrk), "--output", str(out))
            self.assertEqual(pb.returncode, 0, pb.stderr + pb.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["case_id"], "SYNTH-EQ-DEMO-01")
            self.assertEqual(res["result"]["quality_scorecard"]["formulas_analyzed"], 1)

    def test_v3_blocks_dsl_latex_escape_guard_numerator_fix_and_identity(self):
        # 1. Verify extract_latex_symbols no longer deletes \frac numerator or \sqrt/\mathbf/\hat arguments!
        syms = ee.extract_latex_symbols(r"\hat{\beta} = \frac{E}{\sqrt{m} \cdot \mathbf{v}^2}")
        self.assertIn(r"\beta", syms)
        self.assertIn("E", syms)
        self.assertIn("m", syms)
        self.assertIn("v", syms)

        # 2. Verify JSON single-backslash control-char corruption auto-repair
        corrupt = "\x0crac{\theta + \x08eta}{\rho} + \nabla"
        repaired, hits = ee.detect_and_repair_json_latex_escapes(corrupt)
        self.assertIn(r"\frac", repaired)
        self.assertIn(r"\theta", repaired)
        self.assertIn(r"\beta", repaired)
        self.assertIn(r"\rho", repaired)
        self.assertIn(r"\nabla", repaired)
        self.assertGreaterEqual(len(hits), 4)

        # 3. Verify 8-point algebraic identity checker (pass, sign flip, constant factor)
        id_ok = ee._evaluate_identity_check({"check_id": "I1", "lhs_expr": "ln(sqrt(E) / T^2)", "rhs_expr": "0.5 * ln(E) - 2 * ln(T)", "domain": "E > 0, T > 0"})
        self.assertEqual(id_ok["status"], "identity_verified")
        id_sgn = ee._evaluate_identity_check({"check_id": "I2", "lhs_expr": "a - b", "rhs_expr": "b - a"})
        self.assertEqual(id_sgn["status"], "mismatch_sign_flip")
        id_fac = ee._evaluate_identity_check({"check_id": "I3", "lhs_expr": "2 * pi * r", "rhs_expr": "r", "domain": "r > 0"})
        self.assertEqual(id_fac["status"], "mismatch_constant_factor")

        # 4. E2E multi-file --blocks + whole-doc variable mining + reproduce_checks.py with identity checks
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            (inp / "artifacts").mkdir(parents=True)
            cg.write_text_lf(
                inp / "artifacts" / "source-formulas.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<formulas xmlns:mml="http://www.w3.org/1998/Math/MathML">'
                '<disp-formula id="eqn-1"><label>(1)</label>'
                '<mml:math><mml:mi>\u03b7</mml:mi><mml:mo>=</mml:mo><mml:mfrac><mml:msqrt><mml:mi>E</mml:mi></mml:msqrt><mml:msup><mml:mi>T</mml:mi><mml:mn>2</mml:mn></mml:msup></mml:mfrac></mml:math>'
                '</disp-formula></formulas>',
            )
            cg.write_json_lf(inp / "material.json", {"paragraphs": [
                {"paragraph_id": "P1", "text": "Background section with no definitions."},
                {"paragraph_id": "P2", "text": "In our model, where E denotes primary energy (J) and where T represents absolute temperature (K). For E = 16 and T = 2, eta = 1.0."},
            ]})
            cg.write_json_lf(inp / "case.json", {"case_id": "EQ-V3-BLK"})
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            self.assertTrue((wrk / "equation-signals.md").is_file())
            self.assertTrue((wrk / "equation-blocks.starter.txt").is_file())
            sig = (wrk / "equation-signals.md").read_text(encoding="utf-8")
            self.assertIn("primary energy", sig)
            self.assertIn("E=16", sig)

            cg.write_text_lf(
                wrk / "eq_01.txt",
                "=== meta\nstatus: answered\n\n"
                "=== formula eqn-1\n"
                "label: (1)\n"
                "latex: \\eta = \\frac{\\sqrt{E}}{T^2}\n"
                "meaning_summary: Efficiency ratio.\n"
                "derivation_steps:\n"
                "1. Take natural log to obtain 0.5 ln(E) - 2 ln(T).\n\n"
                "=== var eqn-1:\\eta\n"
                "definition: Efficiency\ndefinition_origin: context_inferred\nunit: 1\nunit_status: dimensionless\n\n"
                "=== var eqn-1:E\n"
                "definition: Primary energy\ndefinition_origin: author_defined\nunit: J\nunit_status: explicit\nlocation: P2\nevidence: E denotes primary energy (J)\n\n"
                "=== var eqn-1:T\n"
                "definition: WRONG_TEMP\ndefinition_origin: author_defined\nunit: K\nunit_status: explicit\nlocation: P2\nevidence: T represents absolute temperature (K)\n",
            )
            cg.write_text_lf(
                wrk / "eq_02.txt",
                "=== var eqn-1:T\n"
                "definition: Absolute temperature\n\n"
                "=== numcheck C1\n"
                "formula_id: eqn-1\nexpr: sqrt(E) / (T^2)\nvariables: E=16.0, T=2.0\nreported_value: 1.0\n\n"
                "=== identity ID1\n"
                "formula_id: eqn-1\nlhs_expr: ln(sqrt(E) / (T^2))\nrhs_expr: 0.5 * ln(E) - 2 * ln(T)\ndomain: E > 0, T > 0\n\n"
                "=== claim CL1\n"
                "kind: verified\nsource_id: PAPER\nlocation: P2\nstatement: eta=1.0 verified.\nevidence: eta = 1.0\n",
            )
            pb = _run("build", "--blocks", str(wrk / "eq_01.txt"), str(wrk / "eq_02.txt"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out), "--strict")
            self.assertEqual(pb.returncode, 0, pb.stderr + pb.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["result"]["quality_scorecard"]["identity_verified"], 1)
            self.assertEqual(res["result"]["quality_scorecard"]["numeric_consistent"], 1)
            self.assertEqual(res["result"]["formulas"][0]["latex"], r"\eta = \frac{\sqrt{E}}{T^2}")
            t_var = next(v for v in res["result"]["formulas"][0]["variables"] if v["symbol"] == "T")
            self.assertEqual(t_var["definition"], "Absolute temperature")
            pr = subprocess.run([sys.executable, "-B", str(out / "reproduce_checks.py")], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(pr.returncode, 0)
            self.assertIn("1/1 identity checks", pr.stdout)

    def test_ablation_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("10/10 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
