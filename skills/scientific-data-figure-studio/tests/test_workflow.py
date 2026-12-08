#!/usr/bin/env python3
"""Offline regression suite for scientific-data-figure-studio."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "chart_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestScientificDataFigureStudio(unittest.TestCase):
    def test_cli_help_and_zero_pycache(self):
        for sub in ([], ["init"], ["edit-svg"], ["build"]):
            p = _run(*sub, "--help")
            self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(list(ROOT.rglob("*.pyc")), [])

    def test_end_to_end_create_multipanel_and_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_text_lf(inp / "exp.csv", "dose,wt_mean,wt_sd,ko_mean,ko_sd\n0,1.00,0.08,1.02,0.09\n10,2.45,0.20,1.30,0.12\n50,5.10,0.35,1.85,0.18\n")
            case = {
                "case_id": "FIG-01",
                "output_contract": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["case_id", "status", "result", "claims", "uncertainties"],
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["answered", "partial", "input_error"]},
                        "result": {"type": "object"},
                        "claims": {"type": "array"},
                        "uncertainties": {"type": "object"},
                    },
                },
            }
            cg.write_json_lf(inp / "case.json", case)
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            self.assertFalse(cg.validate_harness_contract(out / "result.json", case_path=inp / "case.json", work_dir=wrk)["valid"])
            spec = cg.read_json_strict(wrk / "chart-spec.starter.json")
            spec.update({
                "output_stem": "dose_response",
                "title": "Dose Response of EGFR Pathway",
                "scientific_entities": ["EGFR"],
                "layout": {"rows": 1, "cols": 2},
                "panels": [
                    {"panel_id": "a", "chart_type": "grouped_bar", "title": "Bar View", "x_label": "Dose", "x_unit": "uM", "y_label": "Signal", "y_unit": "a.u.", "error_bar_semantics": "SD", "sample_size_note": "n=3", "source_file": "exp.csv", "x_col": "dose", "series": [{"label": "WT", "y_col": "wt_mean", "err_col": "wt_sd"}, {"label": "KO", "y_col": "ko_mean", "err_col": "ko_sd"}]},
                    {"panel_id": "b", "chart_type": "line", "title": "Curve View", "x_label": "Dose", "x_unit": "uM", "y_label": "Signal", "y_unit": "a.u.", "error_bar_semantics": "SD", "source_file": "exp.csv", "x_col": "dose", "series": [{"label": "WT", "y_col": "wt_mean", "err_col": "wt_sd"}, {"label": "KO", "y_col": "ko_mean", "err_col": "ko_sd"}]},
                ],
            })
            cg.write_json_lf(wrk / "spec.json", spec)
            cg.write_text_lf(wrk / "ans.md", "Delivered two-panel editable figure bound to `exp.csv`.")
            p_b = _run("build", "--spec", str(wrk / "spec.json"), "--answer-file", str(wrk / "ans.md"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--stdlib-svg")
            self.assertEqual(p_b.returncode, 0, p_b.stderr + p_b.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["status"], "answered")
            self.assertEqual(res["result"]["provenance_count"], 12)
            self.assertTrue((out / "dose_response.svg").is_file())
            self.assertTrue((out / "element-provenance.csv").is_file())
            self.assertFalse((wrk / ".checkpoint_sha").exists())

    def test_source_preserving_edit_mode(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_text_lf(inp / "base.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 160"><g id="bg-keep"><rect id="p_a_s0_r0" x="10" y="10" width="30" height="50" fill="#aaa"/></g><text id="fig-title" x="20" y="20">Draft Title</text></svg>')
            cg.write_json_lf(inp / "case.json", {"case_id": "ED-01", "output_contract": {"case_id": "k", "status": "answered|partial", "result": "o", "claims": "a", "uncertainties": "o"}})
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            dp = cg.read_json_strict(wrk / "data-profile.json")
            self.assertEqual(dp["workflow_mode"], "source_preserving_edit")
            self.assertEqual(_run("edit-svg", "--svg", str(inp / "base.svg"), "--ops", str(ROOT / "assets" / "svg-edit-template.json"), "--out", str(wrk / "ed.svg"), "--log-out", str(wrk / "log.json")).returncode, 0)
            spec = cg.read_json_strict(wrk / "chart-spec.starter.json")
            spec["mode"] = "edited_svg"
            spec["edited_svg_path"] = str(wrk / "ed.svg")
            spec["panels"] = []
            spec["scientific_entities"] = ["BRCA1"]
            cg.write_json_lf(wrk / "spec.json", spec)
            self.assertEqual(_run("build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out)).returncode, 0)
            self.assertIn('id="bg-keep"', (out / "figure_main.svg").read_text(encoding="utf-8"))

    def test_ablation_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("5/5 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
