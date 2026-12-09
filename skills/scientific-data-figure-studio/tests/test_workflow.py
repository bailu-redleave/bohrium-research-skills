#!/usr/bin/env python3
"""Offline regression suite for scientific-data-figure-studio v2.0.0."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "chart_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import chart_engine as ce
import core_guardrails as cg


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestScientificDataFigureStudio(unittest.TestCase):
    def test_cli_help_and_zero_pycache(self):
        for sub in ([], ["init"], ["edit-svg"], ["build"]):
            self.assertEqual(_run(*sub, "--help").returncode, 0)
        self.assertEqual(list(ROOT.rglob("*.pyc")), [])

    def test_stdlib_svg_build_and_provenance(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_text_lf(inp / "d.csv", "cond,val,err\nCtrl,10.0,0.8\nDrug,18.5,1.2\n")
            cg.write_json_lf(inp / "case.json", {
                "case_id": "F-01",
                "output_contract": {
                    "type": "object", "additionalProperties": False,
                    "required": ["case_id", "status", "result", "claims", "uncertainties"],
                    "properties": {
                        "case_id": {"type": "string"}, "status": {"type": "string", "enum": ["answered", "partial"]},
                        "result": {"type": "object"}, "claims": {"type": "array"}, "uncertainties": {"type": "object"},
                    },
                },
            })
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            cg.write_json_lf(wrk / "s.json", {
                "case_id": "F-01", "output_stem": "f01", "mode": "chart_spec", "scientific_entities": ["Drug"],
                "caption": "Drug vs Ctrl",
                "panels": [{"panel_id": "a", "chart_type": "bar", "x_label": "Cond", "y_label": "Resp", "y_unit": "uM", "source_file": "d.csv", "x_col": "cond", "series": [{"label": "Resp", "y_col": "val", "err_col": "err"}]}],
            })
            p = _run("build", "--spec", str(wrk / "s.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--stdlib-svg")
            self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
            val = cg.read_json_strict(out / "validation.json")
            self.assertTrue(val["valid"])
            self.assertEqual(val["checkpoints"]["cp3_data_encoding"]["mapped_elements"], 2)
            self.assertEqual(val["checkpoints"]["cp3_data_encoding"]["max_abs_diff"], 0.0)
            self.assertFalse((wrk / ".checkpoint_sha").exists())

    def test_surgical_edit_svg_all_ops_and_preservation_diff(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_text_lf(inp / "vals.csv", "x,y\nA,15.0\n")
            orig = inp / "base.svg"
            cg.write_text_lf(
                orig,
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 160">'
                '<g id="untouched"><line id="ax" x1="20" y1="120" x2="220" y2="120" stroke="#222"/></g>'
                '<g id="bars"><rect id="r1" x="40" y="80" width="30" height="40" fill="#ff0000"/></g>'
                '<g id="txt"><text id="t1" x="55" y="140" font-size="10">TP53 raw</text></g></svg>',
            )
            ops = wrk / "ops.json"
            cg.write_json_lf(ops, [
                {"action": "replace_color", "old_color": "#ff0000", "new_color": "#0072B2"},
                {"action": "set_text_italic", "id": "t1"},
                {"action": "replace_text", "id": "t1", "old": "raw", "new": "norm"},
                {"action": "scale_rect_bar", "id": "r1", "baseline_y": 120, "old_value": 10.0, "new_value": 15.0},
                {"action": "add_text", "parent_id": "txt", "new_id": "t2", "x": 150, "y": 40, "text": "n=6"},
            ])
            ed, logp = wrk / "ed.svg", wrk / "log.json"
            self.assertEqual(_run("edit-svg", "--svg", str(orig), "--ops", str(ops), "--out", str(ed), "--log-out", str(logp)).returncode, 0)
            cg.write_json_lf(wrk / "spec.json", {
                "case_id": "ED-1", "output_stem": "ed1", "mode": "edited_svg",
                "original_svg_path": str(orig), "edited_svg_path": str(ed), "svg_changelog_path": str(logp),
                "scientific_entities": ["TP53"],
                "panels": [{"panel_id": "a", "source_file": "vals.csv", "x_col": "x", "y_label": "Expr", "series": [{"label": "y", "y_col": "y"}]}],
            })
            self.assertEqual(_run("build", "--spec", str(wrk / "spec.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            cl = cg.read_json_strict(out / "change-log.json")
            self.assertGreaterEqual(len(cl["edits"]), 5)
            self.assertIn("untouched", cl["svg_preservation_diff"]["untouched_layers"])
            val = cg.read_json_strict(out / "validation.json")
            self.assertEqual(val["checkpoints"]["cp3_data_encoding"]["mapped_elements"], 1)

    def test_cp_audits_catch_path_text_truncation_entity_overlap_redgreen(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            svg = b / "bad.svg"
            cg.write_text_lf(
                svg,
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
                '<rect x="10" y="10" width="20" height="20" fill="#ee1111"/>'
                '<rect x="40" y="10" width="20" height="20" fill="#11cc22"/>'
                '<text x="30" y="50" font-size="12">Alpha Long</text>'
                '<text x="31" y="51" font-size="12">Beta Long</text></svg>',
            )
            info = ce.inspect_svg_file(svg)
            self.assertTrue(info["red_green_pair_warning"])
            self.assertGreaterEqual(len(info["text_overlap_warnings"]), 1)

            wrk, out = b / "w", b / "o"
            cg.write_json_lf(wrk / "sp.json", {
                "case_id": "BAD", "output_stem": "bad", "mode": "edited_svg", "edited_svg_path": str(svg),
                "scientific_entities": ["MissingGene"],
                "panels": [{"panel_id": "a", "y_label": "TODO", "y_unit_status": "unlabeled_not_dimensionless", "y_unit": "dimensionless"}],
            })
            self.assertEqual(_run("build", "--spec", str(wrk / "sp.json"), "--work", str(wrk), "--output", str(out)).returncode, 0)
            wt = "\n".join(cg.read_json_strict(out / "validation.json")["warnings"])
            self.assertIn("CP1 entities missing", wt)
            self.assertIn("CP2 potential overlapping", wt)
            self.assertIn("CP4 bright red + bright green", wt)
            self.assertIn("unlabeled unit mislabeled dimensionless", wt)

    def test_jats_xml_table_wrap_ingestion(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_text_lf(inp / "src.xml", '<article><body><table-wrap id="t9"><table><tr><th>Species</th><th>Rate</th></tr><tr><td>E. coli</td><td>3.2</td></tr></table></table-wrap></body></article>')
            self.assertEqual(_run("init", "--input", str(inp), "--work", str(wrk), "--output", str(out)).returncode, 0)
            prof = cg.read_json_strict(wrk / "data-profile.json")
            self.assertEqual(len(prof["tables"]), 1)
            self.assertIn("#t9", prof["tables"][0]["file"])

    def test_matplotlib_advanced_charts_and_brackets(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_json_lf(wrk / "adv.json", {
                "case_id": "ADV", "output_stem": "adv_fig", "mode": "chart_spec",
                "layout": {"rows": 2, "cols": 2},
                "panels": [
                    {"panel_id": "a", "chart_type": "horizontal_bar", "y_label": "Score", "series": [{"label": "S1", "xs": ["Long A", "Long B"], "ys": [4.2, 7.8]}]},
                    {"panel_id": "b", "chart_type": "stacked_bar", "y_label": "Share", "series": [{"label": "P1", "xs": ["G1", "G2"], "ys": [3.0, 4.0]}, {"label": "P2", "xs": ["G1", "G2"], "ys": [2.0, 5.0]}]},
                    {"panel_id": "c", "chart_type": "heatmap", "y_label": "Row", "z_matrix": [[1.0, 0.4], [0.4, 1.0]], "row_labels": ["R1", "R2"], "col_labels": ["C1", "C2"]},
                    {"panel_id": "d", "chart_type": "violin", "y_label": "Dist", "series": [{"label": "A", "xs": [1, 2, 3, 4], "ys": [1.0, 1.4, 1.8, 2.2]}, {"label": "B", "xs": [1, 2, 3, 4], "ys": [3.0, 3.3, 3.9, 4.1]}], "significance_annotations": [{"x1": 1, "x2": 2, "y": 4.3, "h": 0.15, "text": "*"}]},
                ],
            })
            p = _run("build", "--spec", str(wrk / "adv.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out))
            self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
            val = cg.read_json_strict(out / "validation.json")
            self.assertTrue(val["checkpoints"]["cp5_editable_source"]["pass"])
            if cg.try_import_optional("matplotlib") is not None:
                self.assertTrue(val["checkpoints"]["cp6_export_format"]["png"])
                self.assertTrue(val["checkpoints"]["cp6_export_format"]["pdf"])

    def test_minimal_demo_and_reproduce_figure_py(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            demo, wrk, out = b / "demo", b / "wk", b / "out"
            demo.mkdir()
            (demo / "sample-source-data.csv").write_text("group,mean,sd\nCtrl,1.2,0.1\nTreat,2.4,0.2\n", encoding="utf-8")
            (demo / "sample-case.json").write_text(json.dumps({"case_id": "DEMO-1", "output_contract": {"case_id": "id", "status": "answered|partial"}}), encoding="utf-8")
            (demo / "sample-spec.json").write_text(json.dumps({
                "case_id": "DEMO-1", "mode": "chart_spec", "title": "Demo", "status": "answered",
                "panels": [{"panel_id": "a", "chart_type": "bar", "x_label": "Group", "y_label": "Val (a.u.)", "series": [{"name": "m", "source_file": "sample-source-data.csv", "x_col": "group", "y_col": "mean", "err_col": "sd"}]}]
            }), encoding="utf-8")
            self.assertEqual(_run("init", "--case", str(demo / "sample-case.json"), "--input", str(demo), "--work", str(wrk), "--output", str(out)).returncode, 0)
            self.assertEqual(_run("build", "--spec", str(demo / "sample-spec.json"), "--case", str(demo / "sample-case.json"), "--input", str(demo), "--work", str(wrk), "--output", str(out), "--stdlib-svg").returncode, 0)
            pr = subprocess.run([
                sys.executable, "-B", str(out / "reproduce_figure.py"),
                "--engine", str(ENGINE), "--input", str(demo), "--case", str(demo / "sample-case.json"),
                "--work", str(b / "rw"), "--output", str(b / "ro"), "--stdlib-svg",
            ], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(pr.returncode, 0, pr.stderr + pr.stdout)
            self.assertIn("SVG SHA-256 match=True", pr.stdout)

    def test_ablation_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("7/7 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
