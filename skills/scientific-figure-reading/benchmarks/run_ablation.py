#!/usr/bin/env python3
"""Offline same-input ablation benchmark for scientific-figure-reading (synthetic demo cases only)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import math
import pathlib
import struct
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg
import figure_engine as fe


def _make_tiny_png(w: int = 32, h: int = 24) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x80\x90\xa0" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def run_all() -> dict:
    results = []

    # A1: Log10 axis midpoint (true value = 10^-0.5 = 0.316228) vs naive linear interpolation (5.005)
    anchors = [{"px": 400, "value": 0.01}, {"px": 300, "value": 0.1}, {"px": 200, "value": 1.0}, {"px": 100, "value": 10.0}]
    true_y = 10.0 ** (-0.5)
    naive_lin = 0.01 + (400 - 250) / (400 - 100) * (10.0 - 0.01)
    naive_rel_err = abs(naive_lin - true_y) / true_y
    ym = fe._fit_axis_ols(anchors, "log10")
    sk_y, sk_err, _ = fe._apply_axis(250.0, ym, px_err=0.75)
    sk_rel_err = abs(sk_y - true_y) / true_y
    results.append({
        "id": "A1_log10_calibration",
        "baseline_rel_err": round(naive_rel_err, 4),
        "skill_rel_err": round(sk_rel_err, 8),
        "skill_uncertainty": round(sk_err, 6),
        "pass": naive_rel_err > 10.0 and sk_rel_err < 1e-6 and sk_err > 0.0,
    })

    # A2: Literal table numeric fidelity (1.50 -> 1.5 sig-fig loss & swapped/altered cell)
    src_tbl = "Group | Strength (MPa) | Strain\nControl | 42.50 | 1.50\nFilled | 68.25 | 2.10"
    bad_tbl = "Group | Strength (MPa) | Strain\nControl | 42.50 | 1.5\nFilled | 68.52 | 2.10"
    diff_bad = cg.check_literal_numbers_preserved(src_tbl, bad_tbl)
    diff_ok = cg.check_literal_numbers_preserved(src_tbl, src_tbl)
    results.append({
        "id": "A2_literal_table_sigfig_guard",
        "baseline_float_only_misses_1_50": (float("1.50") == float("1.5")),
        "skill_caught_drift": not diff_bad["exact"],
        "missing_tokens": diff_bad["missing"],
        "added_tokens": diff_bad["added"],
        "pass": (not diff_bad["exact"]) and ("1.50" in diff_bad["missing"]) and diff_ok["exact"],
    })

    # A3: Double numeric boundary & JATS spacing quote grounding
    src_p = "CO 2 adsorption reached 15.5 mmol g -1 at 298 K."
    s_trunc = cg.snap_quote_5level("5.5 mmol", src_p)
    s_jats = cg.snap_quote_5level("CO2 adsorption reached 15.5 mmol g-1", src_p)
    results.append({
        "id": "A3_quote_boundary_and_jats",
        "baseline_substr_false_pos": ("5.5 mmol" in src_p),
        "skill_blocks_5_5_in_15_5": not s_trunc["matched"],
        "skill_snaps_jats_spacing": s_jats["matched"],
        "level": s_jats["level"],
        "pass": (not s_trunc["matched"]) and s_jats["matched"],
    })

    # A4: Unlabeled unit != dimensionless + caption-only unprovided figure status upgrade
    with tempfile.TemporaryDirectory() as td:
        base = pathlib.Path(td)
        inp, wrk, out = base / "input", base / "work", base / "output"
        (inp / "artifacts").mkdir(parents=True)
        img_p = inp / "artifacts" / "fig1.png"
        img_p.write_bytes(_make_tiny_png())
        sha = cg.sha256_file(img_p)
        case = {
            "case_id": "SYN-A4",
            "output_contract": {"case_id": "keep", "status": "answered|partial|insufficient_evidence", "result": "obj", "claims": "arr", "uncertainties": "obj"},
            "organizer_supplied_scope": {
                "required_actual_image_files": [{"file": "artifacts/fig1.png", "sha256": sha}],
                "required_literal_source_table_ids": ["P1"],
            },
        }
        cg.write_json_lf(inp / "case.json", case)
        cg.write_json_lf(inp / "material.json", {"paragraphs": [
            {"paragraph_id": "P1", "type": "table", "text": "Table 1: Specimen | Load (N)\nA | 120.5"},
            {"paragraph_id": "P2", "type": "figure_caption", "text": "Fig. 1. Photograph of sample A."},
            {"paragraph_id": "P3", "type": "figure_caption", "text": "Fig. 2. SEM image (pixel file not supplied)."},
        ]})
        p = fe.build_parser()
        fe.cmd_init(p.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-crops"]))
        spec = cg.read_json_strict(wrk / "figure-spec.starter.json")
        # Simulate naive agent erroneously downgrading status to partial and labeling unlabeled unit as dimensionless
        spec["status"] = "partial"
        spec["figures"][0]["figure_type"] = "curve"
        spec["figures"][0]["axes"]["x"]["unit_status"] = "unlabeled_not_dimensionless"
        spec["figures"][0]["axes"]["x"]["unit"] = "dimensionless"
        spec["claims"] = [{"kind": "literal_table", "statement": "Load is 120.5 N", "evidence": "120.5", "source_id": "SYN", "location": "P2"}]
        cg.write_json_lf(wrk / "spec.json", spec)
        fe.cmd_build(p.parse_args(["build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out)]))
        res = cg.read_json_strict(out / "result.json")
        val = cg.read_json_strict(out / "validation.json")
        results.append({
            "id": "A4_scope_status_unit_and_cross_para",
            "status_upgraded_to_answered": res["status"] == "answered",
            "caught_unlabeled_dimensionless": val["scorecard"]["unlabeled_dimensionless_flags"] == 1,
            "suggested_true_para_P1": res["claims"][0]["grounding"]["suggested_paragraph_id"] == "P1",
            "unprovided_fig_gap_recorded": val["scorecard"]["unprovided_caption_only_figures"] == 1,
            "pass": (res["status"] == "answered"
                     and val["scorecard"]["unlabeled_dimensionless_flags"] == 1
                     and res["claims"][0]["grounding"]["suggested_paragraph_id"] == "P1"
                     and val["scorecard"]["unprovided_caption_only_figures"] == 1),
        })

    # A5: Unit magnitude conflict detection (mV vs V)
    conf = fe._detect_unit_magnitude_conflict("V", "Fig. 3. Potential sweep from 0 to 500 mV.")
    results.append({
        "id": "A5_unit_magnitude_conflict",
        "detected_conflict": conf,
        "pass": conf is not None and "mv" in conf.lower(),
    })

    # A6: Spectrum local peak detection + bar_measurements baseline-to-top converter
    peaks = fe.detect_spectrum_peaks([
        {"series": "raman", "x": 400 + i * 50, "y": v, "x_unit": "cm^-1", "y_unit": "a.u."}
        for i, v in enumerate([10, 12, 85, 18, 15, 14, 120, 22, 11])
    ])
    with tempfile.TemporaryDirectory() as td6:
        b6 = pathlib.Path(td6)
        cal6 = {
            "mode": "xy_axes", "figure_id": "BAR1",
            "x_axis": {"scale": "linear", "anchors": [{"px": 0, "value": 0}, {"px": 100, "value": 10}]},
            "y_axis": {"scale": "linear", "unit": "MPa", "anchors": [{"px": 200, "value": 0}, {"px": 0, "value": 100}]},
            "points": [],
            "bar_measurements": [{"label": "MutA", "baseline_px": 200, "top_px": 50, "err_top_px": 30}],
        }
        cg.write_json_lf(b6 / "cal6.json", cal6)
        fe.cmd_digitize(fe.build_parser().parse_args(["digitize", "--calib", str(b6 / "cal6.json"), "--out", str(b6 / "out6.json")]))
        d6 = cg.read_json_strict(b6 / "out6.json")
        bar0 = d6["bar_measurements"][0]
        results.append({
            "id": "A6_spectrum_peaks_and_bar_height",
            "peaks_found": len(peaks), "top_peak_x": peaks[0]["x"] if peaks else None,
            "bar_height": bar0["bar_height"], "err_span": bar0["error_bar_span"],
            "pass": len(peaks) == 2 and peaks[0]["x"] == 700 and abs(bar0["bar_height"] - 75.0) < 1e-6 and abs(bar0["error_bar_span"] - 10.0) < 1e-6,
        })

    # A7: JATS XML <table-wrap> & <fig> caption ingestion
    with tempfile.TemporaryDirectory() as td7:
        b7 = pathlib.Path(td7)
        inp7, wrk7, out7 = b7 / "in", b7 / "wk", b7 / "out"
        inp7.mkdir()
        cg.write_json_lf(inp7 / "case.json", {"case_id": "XML-FIG"})
        cg.write_text_lf(
            inp7 / "paper.xml",
            '<article><body><fig id="f1"><caption><p>Fig. 1. Raman spectrum from 400 to 800 cm-1.</p></caption></fig>'
            '<table-wrap id="t1"><caption><p>Table 1. Peak positions.</p></caption><table><tr><th>Peak</th><th>Shift</th></tr><tr><td>P1</td><td>700.0</td></tr></table></table-wrap></body></article>',
        )
        fe.cmd_init(fe.build_parser().parse_args(["init", "--input", str(inp7), "--work", str(wrk7), "--output", str(out7), "--no-crops"]))
        idx7 = cg.read_json_strict(wrk7 / "material-index.json")
        uids = {u["paragraph_id"]: u["kind"] for u in idx7["units"]}
        results.append({
            "id": "A7_jats_xml_table_and_fig_caption",
            "units_found": uids,
            "pass": uids.get("t1") == "table" and uids.get("f1") == "figure_caption",
        })

    passed = sum(1 for r in results if r["pass"])
    print(f"=== OFFLINE ABLATION (SYNTHETIC, NON-OFFICIAL): {passed}/{len(results)} PASS ===")
    for r in results:
        print(f"  [{'PASS' if r['pass'] else 'FAIL'}] {r['id']}: {json.dumps({k: v for k, v in r.items() if k not in ('id', 'pass')}, ensure_ascii=False)}")
    if passed != len(results):
        raise SystemExit(1)
    return {"passed": passed, "total": len(results), "cases": results}


if __name__ == "__main__":
    run_all()
