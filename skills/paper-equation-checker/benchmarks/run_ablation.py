#!/usr/bin/env python3
"""Offline same-input ablation benchmark for paper-equation-checker v2.0.0 (synthetic only)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import math
import pathlib
import tempfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg
import equation_engine as ee


def run_all() -> dict:
    cases = []

    # A1: Presentation MathML -> LaTeX fidelity (fraction, sub/sup, sqrt, Greek)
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
        "id": "A1_mathml_fraction_sqrt_greek",
        "latex": tex, "balanced": bal["balanced"],
        "pass": (r"\frac" in tex and r"\eta" in tex and r"\sqrt" in tex and bal["balanced"]),
    })

    # A2: Matrix (<mtable>), piecewise cases, and <mmultiscripts> (regression test for v1 tag bug)
    mml_mat = (
        '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">'
        '<mml:mtable><mml:mtr><mml:mtd><mml:mi>a</mml:mi></mml:mtd><mml:mtd><mml:mi>b</mml:mi></mml:mtd></mml:mtr>'
        '<mml:mtr><mml:mtd><mml:mi>c</mml:mi></mml:mtd><mml:mtd><mml:mi>d</mml:mi></mml:mtd></mml:mtr></mml:mtable>'
        '</mml:math>'
    )
    mml_pw = (
        '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">'
        '<mml:mi>f</mml:mi><mml:mo>=</mml:mo><mml:mfenced open="{" close="">'
        '<mml:mtable><mml:mtr><mml:mtd><mml:mi>x</mml:mi></mml:mtd><mml:mtd><mml:mtext>if x&gt;0</mml:mtext></mml:mtd></mml:mtr>'
        '<mml:mtr><mml:mtd><mml:mn>0</mml:mn></mml:mtd><mml:mtd><mml:mtext>otherwise</mml:mtext></mml:mtd></mml:mtr></mml:mtable>'
        '</mml:mfenced></mml:math>'
    )
    mml_iso = (
        '<mml:math xmlns:mml="http://www.w3.org/1998/Math/MathML">'
        '<mml:mmultiscripts><mml:mi>C</mml:mi><mml:mn>2</mml:mn><mml:none/>'
        '<mml:mprescripts/><mml:mn>6</mml:mn><mml:mn>14</mml:mn></mml:mmultiscripts></mml:math>'
    )
    t_mat = ee.mathml_to_latex(ET.fromstring(mml_mat))
    t_pw = ee.mathml_to_latex(ET.fromstring(mml_pw))
    t_iso = ee.mathml_to_latex(ET.fromstring(mml_iso))
    cases.append({
        "id": "A2_matrix_piecewise_and_multiscripts",
        "matrix": t_mat, "piecewise": t_pw, "isotope": t_iso,
        "pass": (r"\begin{matrix}" in t_mat and r"\begin{cases}" in t_pw and "_{6}^{14}" in t_iso and "_{2}" in t_iso),
    })

    # A3: JATS XML context paragraphs, table-wrap, "where ..." variable hints, and <xref> DAG
    with tempfile.TemporaryDirectory() as td:
        xp = pathlib.Path(td) / "publisher-source.xml"
        xp.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<article xmlns:mml="http://www.w3.org/1998/Math/MathML"><body><sec><title>Model</title>'
            '<p id="xp1">Energy follows <disp-formula id="eq1"><label>(1)</label>'
            '<mml:math><mml:mi>E</mml:mi><mml:mo>=</mml:mo><mml:mi>k</mml:mi><mml:mo>\u00b7</mml:mo><mml:mi>T</mml:mi></mml:math>'
            '</disp-formula> where k denotes the thermal coefficient.</p>'
            '<p id="xp2">Combining with <xref ref-type="disp-formula" rid="eq1">Eq. (1)</xref> yields '
            '<disp-formula id="eq2"><label>(2)</label><alternatives><tex-math>P = E / t</tex-math></alternatives></disp-formula>.</p>'
            '<table-wrap id="tab1"><caption><p>Constants</p></caption><table><tr><th>k</th><th>2.5</th></tr></table></table-wrap>'
            '</sec><back><ref-list><ref><p>Ignored bibliography entry.</p></ref></ref-list></back></body></article>',
            encoding="utf-8",
        )
        fms, xunits, xedges, nerrs = ee._extract_formulas_and_context_from_xml(xp, "publisher-source.xml")
        cases.append({
            "id": "A3_jats_context_tables_and_xref_dag",
            "n_formulas": len(fms), "n_units": len(xunits), "xref": xedges, "hints": fms[0].get("variable_hints"),
            "pass": (len(fms) == 2 and len(xunits) == 3 and "eq1" in xedges.get("eq2", []) and "k" in fms[0].get("variable_hints", {}) and not nerrs),
        })

    # A4: Cross-formula symbol overloading & SI dimension conflict audit
    confs = ee.detect_symbol_conflicts([
        {"formula_id": "eq1", "symbol": "k", "definition": "first-order decay rate constant", "unit": "s^-1"},
        {"formula_id": "eq2", "symbol": "k", "definition": "Boltzmann energy per kelvin", "unit": "J/K"},
    ])
    kinds = {c["kind"] for c in confs}
    cases.append({
        "id": "A4_symbol_overloading_conflict",
        "detected_kinds": sorted(kinds),
        "pass": "unit_dimension_conflict" in kinds and "definition_overloading" in kinds,
    })

    # A5: Safe numeric diagnosis (consistent, sign flip, 10^3 prefix, 2*pi, ln(10), DoS exponent guard)
    c_ok = ee._evaluate_numeric_check({"check_id": "ok", "expr": "a*b", "variables": {"a": 2.5, "b": 4.0}, "reported_value": 10.0})
    c_sgn = ee._evaluate_numeric_check({"check_id": "sgn", "expr": "a - b", "variables": {"a": 3.0, "b": 8.0}, "reported_value": 5.0})
    c_mag = ee._evaluate_numeric_check({"check_id": "mag", "expr": "v / r", "variables": {"v": 5.0, "r": 100.0}, "reported_value": 50.0})
    c_2pi = ee._evaluate_numeric_check({"check_id": "fac", "expr": "2 * pi * f", "variables": {"f": 10.0}, "reported_value": 10.0})
    c_ln10 = ee._evaluate_numeric_check({"check_id": "log", "expr": "ln(x)", "variables": {"x": 100.0}, "reported_value": math.log10(100.0)})
    dos_blocked = False
    try:
        ee.safe_eval_math("9**9**9", {})
    except ValueError:
        dos_blocked = True
    cases.append({
        "id": "A5_numeric_diagnosis_and_dos_guard",
        "ok": c_ok["status"], "sign": c_sgn["status"], "mag": c_mag["status"],
        "two_pi": c_2pi["status"], "ln10": c_ln10["status"], "dos_blocked": dos_blocked,
        "pass": (
            c_ok["status"] == "consistent" and c_sgn["status"] == "mismatch_sign_flip"
            and c_mag["status"] == "mismatch_magnitude_10x"
            and c_2pi["status"] == "mismatch_constant_factor"
            and c_ln10["status"] == "mismatch_constant_factor" and dos_blocked
        ),
    })

    # A6: Refuse zero-fill on missing variable + Unicode superscript SI dimensional analysis
    c_miss = ee._evaluate_numeric_check({"check_id": "m", "expr": "x + y", "variables": {"x": 5.0, "y": None}, "reported_value": 5.0})
    d_ok = ee._evaluate_dimension_check({"lhs_unit": "J", "rhs_unit": "kg\u00b7m\u00b2\u00b7s\u207b\u00b2"})
    d_sc = ee._evaluate_dimension_check({"lhs_unit": "mV", "rhs_unit": "V"})
    d_bad = ee._evaluate_dimension_check({"lhs_unit": "kJ/mol", "rhs_unit": "N"})
    cases.append({
        "id": "A6_no_zero_fill_and_si_unicode",
        "missing": c_miss["status"], "unicode_si": d_ok["status"],
        "scale": d_sc["scale_ratio_lhs_over_rhs"], "bad": d_bad["status"],
        "pass": (
            c_miss["status"] == "not_computable_missing_input" and c_miss["computed_value"] is None
            and d_ok["status"] == "consistent" and d_sc["status"] == "unit_scale_mismatch"
            and d_sc["scale_ratio_lhs_over_rhs"] == 0.001 and d_bad["status"] == "dimension_mismatch"
        ),
    })

    # A7: Genuine missing-formula branch anti-overclaim downgrade + explicit metric pre-scan
    with tempfile.TemporaryDirectory() as td:
        b = pathlib.Path(td)
        inp, wrk, out = b / "in", b / "wk", b / "out"
        inp.mkdir()
        cg.write_json_lf(inp / "case.json", {"case_id": "MISS-EQ", "output_contract": {"case_id": "k", "status": "answered|partial|insufficient_evidence", "result": "o", "claims": "a", "uncertainties": "o"}})
        cg.write_json_lf(inp / "material.json", {"paragraphs": [{"paragraph_id": "P1", "text": "The model cost $50 million vs $80 million and achieved F1 = 0.84 with n = 120."}]})
        pr = ee.build_parser()
        ee.cmd_init(pr.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out)]))
        idx = cg.read_json_strict(wrk / "material-index.json")
        spec = cg.read_json_strict(wrk / "equation-spec.starter.json")
        spec["status"] = "answered"  # Overclaim attempt on missing-formula snapshot
        cg.write_json_lf(wrk / "spec.json", spec)
        ee.cmd_build(pr.parse_args(["build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--work", str(wrk), "--output", str(out)]))
        res = cg.read_json_strict(out / "result.json")
        metrics_found = [m["metric"] for m in idx.get("explicit_metrics", [])]
        cases.append({
            "id": "A7_missing_formula_branch_guard",
            "mode": res["result"]["formula_source_mode"],
            "downgraded_status": res["status"],
            "explicit_metrics": metrics_found,
            "pass": res["result"]["formula_source_mode"] == "no_formula_source" and res["status"] == "partial" and any("0.84" in m for m in metrics_found),
        })

    # A8: Fix v2 numerator/sqrt/mathbf symbol deletion bug in extract_latex_symbols
    syms_a8 = ee.extract_latex_symbols(r"\hat{\beta} = \frac{E}{\sqrt{m} \cdot \mathbf{v}^2}")
    cases.append({
        "id": "A8_latex_symbol_numerator_preservation",
        "symbols": syms_a8,
        "pass": all(s in syms_a8 for s in (r"\beta", "E", "m", "v")),
    })

    # A9: JSON single-backslash LaTeX control-char corruption guard (\frac/\theta/\beta/\rho/\nabla)
    rep_a9, hits_a9 = ee.detect_and_repair_json_latex_escapes("\x0crac{\theta + \x08eta}{\rho} + \nabla")
    cases.append({
        "id": "A9_json_latex_control_char_repair",
        "repaired": rep_a9, "hits": len(hits_a9),
        "pass": (r"\frac" in rep_a9 and r"\theta" in rep_a9 and r"\beta" in rep_a9 and r"\rho" in rep_a9 and r"\nabla" in rep_a9),
    })

    # A10: 8-point algebraic derivation identity check (verified, sign flip, constant factor)
    id_ok = ee._evaluate_identity_check({"check_id": "I1", "lhs_expr": "ln(sqrt(E)/T^2)", "rhs_expr": "0.5*ln(E)-2*ln(T)", "domain": "E > 0, T > 0"})
    id_sgn = ee._evaluate_identity_check({"check_id": "I2", "lhs_expr": "x - y", "rhs_expr": "y - x"})
    id_fac = ee._evaluate_identity_check({"check_id": "I3", "lhs_expr": "2*pi*f", "rhs_expr": "f", "domain": "f > 0"})
    cases.append({
        "id": "A10_derivation_identity_8point_verifier",
        "ok": id_ok["status"], "sign": id_sgn["status"], "factor": id_fac["status"],
        "pass": (id_ok["status"] == "identity_verified" and id_sgn["status"] == "mismatch_sign_flip" and id_fac["status"] == "mismatch_constant_factor"),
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
