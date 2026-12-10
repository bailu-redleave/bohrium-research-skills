#!/usr/bin/env python3
"""Offline same-input ablation benchmark for paper-equation-checker (synthetic only)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import tempfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg
import equation_engine as ee


def run_all() -> dict:
    cases = []

    # A1: Presentation MathML -> LaTeX fidelity
    mml = (
        '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">'
        '<mml:msub><mml:mi>\u03b7</mml:mi><mml:mi>max</mml:mi></mml:msub>'
        '<mml:mo>=</mml:mo>'
        '<mml:mfrac><mml:mrow><mml:msqrt><mml:msub><mml:mi>E</mml:mi><mml:mn>1</mml:mn></mml:msub></mml:msqrt></mml:mrow>'
        '<mml:mrow><mml:msup><mml:mi>T</mml:mi><mml:mn>2</mml:mn></mml:msup></mml:mrow></mml:mfrac>'
        '</mml:math>'
    )
    tex = ee.mathml_to_latex(ET.fromstring(mml))
    bal = ee.check_latex_balance(tex)
    cases.append({
        "id": "A1_mathml_to_latex",
        "latex": tex, "balanced": bal["balanced"],
        "pass": (r"\frac" in tex and r"\alpha" not in tex and r"\eta" in tex and r"\sqrt" in tex and bal["balanced"]),
    })

    # A2: Safe numeric diagnosis (sign flip + 10^3 prefix error + DoS exponent guard)
    c_ok = ee._evaluate_numeric_check({"check_id": "ok", "expr": "a*b", "variables": {"a": 2.5, "b": 4.0}, "reported_value": 10.0})
    c_sgn = ee._evaluate_numeric_check({"check_id": "sgn", "expr": "a - b", "variables": {"a": 3.0, "b": 8.0}, "reported_value": 5.0})
    c_mag = ee._evaluate_numeric_check({"check_id": "mag", "expr": "v / r", "variables": {"v": 5.0, "r": 100.0}, "reported_value": 50.0})
    dos_blocked = False
    try:
        ee.safe_eval_math("9**9**9", {})
    except ValueError:
        dos_blocked = True
    cases.append({
        "id": "A2_numeric_diagnosis_and_dos_guard",
        "ok": c_ok["status"], "sign": c_sgn["status"], "mag": c_mag["status"], "dos_blocked": dos_blocked,
        "pass": c_ok["status"] == "consistent" and c_sgn["status"] == "mismatch_sign_flip" and c_mag["status"] == "mismatch_magnitude_10x" and dos_blocked,
    })

    # A3: Refuse to fill missing variable with 0
    c_miss = ee._evaluate_numeric_check({"check_id": "m", "expr": "x + y", "variables": {"x": 5.0, "y": None}, "reported_value": 5.0})
    cases.append({
        "id": "A3_no_zero_fill_missing_var",
        "status": c_miss["status"],
        "pass": c_miss["status"] == "not_computable_missing_input" and c_miss["computed_value"] is None,
    })

    # A4: SI dimensional analysis
    d_ok = ee._evaluate_dimension_check({"lhs_unit": "J", "rhs_unit": "kg*m^2/s^2"})
    d_sc = ee._evaluate_dimension_check({"lhs_unit": "mV", "rhs_unit": "V"})
    d_bad = ee._evaluate_dimension_check({"lhs_unit": "N", "rhs_unit": "J"})
    cases.append({
        "id": "A4_si_dimensional_analysis",
        "ok": d_ok["status"], "scale": (d_sc["status"], d_sc["scale_ratio_lhs_over_rhs"]), "bad": d_bad["status"],
        "pass": d_ok["status"] == "consistent" and d_sc["status"] == "unit_scale_mismatch" and d_sc["scale_ratio_lhs_over_rhs"] == 0.001 and d_bad["status"] == "dimension_mismatch",
    })

    # A5: Genuine missing-formula branch anti-overclaim downgrade
    with tempfile.TemporaryDirectory() as td:
        b = pathlib.Path(td)
        inp, wrk, out = b / "in", b / "wk", b / "out"
        inp.mkdir()
        cg.write_json_lf(inp / "case.json", {"case_id": "MISS-EQ", "output_contract": {"case_id": "k", "status": "answered|partial|insufficient_evidence", "result": "o", "claims": "a", "uncertainties": "o"}})
        cg.write_json_lf(inp / "material.json", {"paragraphs": [{"paragraph_id": "P1", "text": "The model cost $50 million vs $80 million and achieved F1 = 0.84."}]})
        pr = ee.build_parser()
        ee.cmd_init(pr.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out)]))
        spec = cg.read_json_strict(wrk / "equation-spec.starter.json")
        spec["status"] = "answered"  # Overclaim attempt on missing-formula snapshot
        cg.write_json_lf(wrk / "spec.json", spec)
        ee.cmd_build(pr.parse_args(["build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out)]))
        res = cg.read_json_strict(out / "result.json")
        cases.append({
            "id": "A5_missing_formula_branch_guard",
            "mode": res["result"]["formula_source_mode"],
            "downgraded_status": res["status"],
            "pass": res["result"]["formula_source_mode"] == "no_formula_source" and res["status"] == "partial",
        })

    passed = sum(1 for c in cases if c["pass"])
    print(f"=== OFFLINE ABLATION (SYNTHETIC, NON-OFFICIAL): {passed}/{len(cases)} PASS ===")
    for c in cases:
        print(f"  [{'PASS' if c['pass'] else 'FAIL'}] {c['id']}: {json.dumps({k: v for k, v in c.items() if k not in ('id', 'pass')}, ensure_ascii=False)}")
    if passed != len(cases):
        raise SystemExit(1)
    return {"passed": passed, "total": len(cases)}


if __name__ == "__main__":
    run_all()
