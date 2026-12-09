#!/usr/bin/env python3
"""Comprehensive offline regression suite for scientific-figure-reading."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import math
import pathlib
import struct
import subprocess
import tempfile
import unittest
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "figure_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg


def _png_bytes(w: int = 40, h: int = 30) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x40\x80\xc0" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ENGINE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


class TestScientificFigureReading(unittest.TestCase):
    def test_cli_help_and_zero_pycache(self):
        for sub in ([], ["init"], ["digitize"], ["build"]):
            p = _run_cli(*sub, "--help")
            self.assertEqual(p.returncode, 0, p.stderr)
        pycs = list(ROOT.rglob("*.pyc"))
        self.assertEqual(pycs, [], f"Leaked bytecode files: {pycs}")

    def test_case1_photo_scope_answered_and_checkpoint_guard(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "input", b / "work", b / "output"
            (inp / "artifacts").mkdir(parents=True)
            img = inp / "artifacts" / "C01-fig1.png"
            img.write_bytes(_png_bytes(120, 80))
            sha = cg.sha256_file(img)
            case = {
                "case_id": "C01",
                "output_contract": {
                    "case_id": "原样保留",
                    "status": "answered|partial|insufficient_evidence|input_error",
                    "result": "主结果",
                    "claims": "结论列表",
                    "uncertainties": "不确定性",
                },
                "organizer_supplied_scope": {
                    "actual_scientific_domain": "Additive manufacturing mechanical specimen",
                    "required_actual_image_files": [{"file": "artifacts/C01-fig1.png", "sha256": sha}],
                    "required_literal_source_table_ids": ["C01-P003"],
                },
            }
            cg.write_json_lf(inp / "case.json", case)
            cg.write_json_lf(inp / "material.json", {"paragraphs": [
                {"paragraph_id": "C01-P003", "type": "table", "text": "Table 1 | UTS (MPa) | Elongation (%%)\nBase | 31.40 | 4.20\nFilled | 49.85 | 3.10"},
                {"paragraph_id": "C01-P010", "type": "figure_caption", "text": "Fig. 1. Cutaway photo of robotic gripper."},
                {"paragraph_id": "C01-P020", "type": "figure_caption", "text": "Fig. 3. Tensile curve (pixel image omitted)."},
            ]})

            p_init = _run_cli("init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-crops")
            self.assertEqual(p_init.returncode, 0, p_init.stderr)
            self.assertLessEqual(len(p_init.stdout.splitlines()), 40)

            # Verify early checkpoint anti-bypass catches unreplaced result.json
            ck_val = cg.validate_harness_contract(out / "result.json", case_path=inp / "case.json", work_dir=wrk)
            self.assertFalse(ck_val["valid"])
            self.assertTrue(any("checkpoint" in e for e in ck_val["errors"]))

            spec = cg.read_json_strict(wrk / "figure-spec.starter.json")
            spec["figures"][0]["figure_type"] = "photo"
            spec["figures"][0]["is_quantitative"] = False
            spec["figures"][0]["axes"]["x"]["applicable"] = False
            spec["figures"][0]["axes"]["y"]["applicable"] = False
            spec["figures"][0]["visual_observations"] = ["Cutaway photo showing internal reinforcement channel."]
            spec["claims"] = [
                {"kind": "literal_table", "statement": "Filled UTS is 49.85 MPa vs Base 31.40 MPa.", "evidence": "49.85", "source_id": "C01-PAPER", "location": "C01-P003"},
                {"kind": "direct", "statement": "Gripper shows cutaway cavity.", "evidence": "Visual photo inspection", "source_id": "C01-PAPER", "location": "artifacts/C01-fig1.png"},
            ]
            cg.write_json_lf(wrk / "figure-spec.json", spec)
            cg.write_text_lf(wrk / "answer.md", "## Summary\nAll required supplied objects parsed cleanly.")

            p_bld = _run_cli("build", "--spec", str(wrk / "figure-spec.json"), "--answer-file", str(wrk / "answer.md"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out))
            self.assertEqual(p_bld.returncode, 0, p_bld.stderr + p_bld.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["case_id"], "C01")
            self.assertEqual(res["status"], "answered")
            self.assertFalse((wrk / ".checkpoint_sha").exists())
            self.assertTrue((out / "figure-analysis-report.md").is_file())
            self.assertTrue((out / "claims-evidence.csv").is_file())
            self.assertTrue((out / "tables-literal.csv").is_file())
            self.assertEqual(res["result"]["quality_scorecard"]["unprovided_caption_only_figures"], 1)

    def test_case2_digitize_xy_dual_axis_and_scalebar(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            # Test template asset directly (locks doc/asset alignment)
            p_xy = _run_cli("digitize", "--calib", str(ROOT / "assets" / "calib-template.json"), "--out", str(b / "xy.json"), "--csv-out", str(b / "xy.csv"))
            self.assertEqual(p_xy.returncode, 0, p_xy.stderr)
            xy = cg.read_json_strict(b / "xy.json")
            self.assertAlmostEqual(xy["points"][0]["x"], 10.0, places=5)
            self.assertAlmostEqual(xy["points"][0]["y"], 10.0 ** (-0.5), places=5)
            self.assertGreater(xy["points"][0]["y_err"], 0.0)
            self.assertTrue((b / "xy.csv").is_file())

            # Scalebar test
            sb_cfg = {
                "mode": "scalebar",
                "scalebar": {"p1": [10, 100], "p2": [210, 100], "physical_value": 50.0, "unit": "um"},
                "measurements": [{"label": "grain_A", "p1": [0, 0], "p2": [60, 80]}],
            }
            cg.write_json_lf(b / "sb.json", sb_cfg)
            p_sb = _run_cli("digitize", "--calib", str(b / "sb.json"), "--out", str(b / "sb_out.json"))
            self.assertEqual(p_sb.returncode, 0, p_sb.stderr)
            sb = cg.read_json_strict(b / "sb_out.json")
            self.assertAlmostEqual(sb["measurements"][0]["value"], 25.0, places=5)
            self.assertGreater(sb["measurements"][0]["uncertainty"], 0.0)

    def test_case3_missing_corrupt_and_strict_schema_additional_props(self):
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "input", b / "work", b / "output"
            (inp / "artifacts").mkdir(parents=True)
            (inp / "artifacts" / "corrupt.png").write_bytes(b"")  # empty corrupt file
            case = {
                "case_id": 42,
                "output_contract": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["case_id", "status", "result", "claims", "uncertainties"],
                    "properties": {
                        "case_id": {"type": "integer"},
                        "status": {"type": "string", "enum": ["answered", "partial", "insufficient_evidence"]},
                        "result": {"type": "object"},
                        "claims": {"type": "array"},
                        "uncertainties": {"type": "object"},
                    },
                },
                "organizer_supplied_scope": {
                    "required_actual_image_files": [
                        {"file": "artifacts/corrupt.png"},
                        {"file": "artifacts/missing.png"},
                    ],
                },
            }
            cg.write_json_lf(inp / "case.json", case)
            p_init = _run_cli("init", "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-crops")
            self.assertEqual(p_init.returncode, 0, p_init.stderr)
            spec = cg.read_json_strict(wrk / "figure-spec.starter.json")
            cg.write_json_lf(wrk / "spec.json", spec)
            p_bld = _run_cli("build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out))
            self.assertEqual(p_bld.returncode, 0, p_bld.stderr + p_bld.stdout)
            res = cg.read_json_strict(out / "result.json")
            self.assertIs(type(res["case_id"]), int)
            self.assertEqual(res["case_id"], 42)
            self.assertEqual(res["status"], "partial")
            # Strict json_equal checks True != 1
            self.assertFalse(cg.json_equal(True, 1))
            with self.assertRaises(ValueError):
                cg.read_json_strict('{"a": 1, "a": 2}')

    def test_spectrum_peaks_bar_height_and_jats_xml(self):
        import figure_engine as fe
        peaks = fe.detect_spectrum_peaks([
            {"series": "spec", "x": 100 * i, "y": v} for i, v in enumerate([1, 2, 15, 3, 2, 20, 4])
        ])
        self.assertEqual(len(peaks), 2)
        self.assertEqual(peaks[0]["x"], 500)
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            inp, wrk, out = b / "in", b / "wk", b / "out"
            inp.mkdir()
            cg.write_json_lf(inp / "case.json", {"case_id": "XML-R02"})
            cg.write_text_lf(inp / "src.xml", '<article><body><fig id="fg1"><caption><p>Fig 1 caption.</p></caption></fig><table-wrap id="tb1"><table><tr><th>K</th><th>V</th></tr><tr><td>A</td><td>1.50</td></tr></table></table-wrap></body></article>')
            self.assertEqual(_run_cli("init", "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-crops").returncode, 0)
            idx = cg.read_json_strict(wrk / "material-index.json")
            by_id = {u["paragraph_id"]: u for u in idx["units"]}
            self.assertIn("tb1", by_id)
            self.assertIn("fg1", by_id)

    def test_minimal_demo_fixture_runs_end_to_end(self):
        demo = ROOT / "examples" / "minimal-demo"
        with tempfile.TemporaryDirectory() as td:
            b = pathlib.Path(td)
            wrk, out = b / "wk", b / "out"
            self.assertEqual(_run_cli("init", "--case", str(demo / "sample-case.json"), "--input", str(demo), "--work", str(wrk), "--output", str(out), "--no-crops").returncode, 0)
            self.assertEqual(_run_cli("build", "--spec", str(wrk / "figure-spec.starter.json"), "--case", str(demo / "sample-case.json"), "--work", str(wrk), "--output", str(out)).returncode, 0)
            res = cg.read_json_strict(out / "result.json")
            self.assertEqual(res["case_id"], "SYNTH-R02-DEMO-01")

    def test_ablation_benchmark_passes(self):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks" / "run_ablation.py")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
        self.assertIn("7/7 PASS", p.stdout)


if __name__ == "__main__":
    unittest.main()
