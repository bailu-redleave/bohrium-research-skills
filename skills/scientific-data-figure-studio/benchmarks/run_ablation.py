#!/usr/bin/env python3
"""Offline same-input ablation benchmark for scientific-data-figure-studio (synthetic cases only)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import chart_engine as ce
import core_guardrails as cg


def run_all() -> dict:
    cases = []
    with tempfile.TemporaryDirectory() as td:
        b = pathlib.Path(td)

        # A1: Detect path-converted (non-editable) SVG vs editable SVG with real <text>
        bad_svg = b / "outlined.svg"
        cg.write_text_lf(bad_svg, '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"><path d="M0 0 L10 10"/></svg>')
        bad_info = ce.inspect_svg_file(bad_svg)
        inp, wrk, out = b / "inp", b / "wrk", b / "out"
        inp.mkdir()
        cg.write_text_lf(inp / "data.csv", "group,mean_val,sd_val\nWT,12.40,1.10\nKO,28.75,2.30\n")
        cg.write_json_lf(inp / "case.json", {"case_id": "SYN-F1", "output_contract": {"case_id": "k", "status": "answered|partial", "result": "o", "claims": "a", "uncertainties": "o"}})
        p = ce.build_parser()
        ce.cmd_init(p.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out)]))
        spec = cg.read_json_strict(wrk / "chart-spec.starter.json")
        spec["title"] = "BRCA1 Expression"
        spec["scientific_entities"] = ["BRCA1"]
        spec["panels"][0].update({
            "chart_type": "bar", "title": "Expression", "x_label": "Genotype", "y_label": "Relative Level",
            "y_unit": "fold", "error_bar_semantics": "SD", "sample_size_note": "n = 6",
            "series": [{"label": "BRCA1", "y_col": "mean_val", "err_col": "sd_val"}],
        })
        cg.write_json_lf(wrk / "spec.json", spec)
        ce.cmd_build(p.parse_args(["build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--stdlib-svg"]))
        good_info = ce.inspect_svg_file(out / "figure_main.svg")
        cases.append({
            "id": "A1_editable_svg_text_vs_outlined_path",
            "outlined_svg_editable": bad_info["text_editable_likely"],
            "skill_svg_text_nodes": good_info["text_count"],
            "skill_svg_provenance_attrs": good_info["provenance_attr_count"],
            "pass": (not bad_info["text_editable_likely"]) and good_info["text_count"] >= 8 and good_info["provenance_attr_count"] == 2,
        })

        # A2: Exact bidirectional source-data provenance
        val = cg.read_json_strict(out / "validation.json")
        cp3 = val["checkpoints"]["cp3_data_encoding"]
        cases.append({
            "id": "A2_bidirectional_provenance",
            "mapped_elements": cp3["mapped_elements"],
            "max_abs_diff": cp3["max_abs_diff"],
            "pass": cp3["mapped_elements"] == 2 and cp3["max_abs_diff"] == 0.0,
        })

        # A3: Source-preserving surgical SVG edit retains untouched layers/IDs
        src_svg = b / "orig.svg"
        cg.write_text_lf(src_svg, (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 200">'
            '<g id="untouched-layer"><circle id="keep-dot" cx="50" cy="50" r="5" fill="#009E73"/></g>'
            '<g id="labels"><text id="fig-title" x="10" y="20">Draft Title</text></g>'
            '<rect id="p_a_s0_r0" x="40" y="80" width="20" height="40" fill="#ff0000"/>'
            '</svg>'
        ))
        ed_svg = b / "edited.svg"
        log_p = b / "ed_log.json"
        ce.cmd_edit_svg(p.parse_args(["edit-svg", "--svg", str(src_svg), "--ops", str(ROOT / "assets" / "svg-edit-template.json"), "--out", str(ed_svg), "--log-out", str(log_p)]))
        ed_txt = ed_svg.read_text(encoding="utf-8")
        ed_log = cg.read_json_strict(log_p)
        cases.append({
            "id": "A3_source_preserving_svg_edit",
            "kept_untouched_layer": ('id="untouched-layer"' in ed_txt and 'id="keep-dot"' in ed_txt),
            "applied_edits": ed_log["edits_applied"],
            "pass": ('id="untouched-layer"' in ed_txt and "BRCA1 Variants" in ed_txt and ed_log["edits_applied"] == 3),
        })

        # A4: Truncated bar y-axis baseline & missing scientific entity detection
        spec_bad = dict(spec)
        spec_bad["scientific_entities"] = ["TP53_TYPO"]
        spec_bad["panels"] = [dict(spec["panels"][0], y_zero_baseline=False, y_unit_status="unlabeled_not_dimensionless", y_unit="dimensionless")]
        cg.write_json_lf(wrk / "spec_bad.json", spec_bad)
        out2 = b / "out2"
        ce.cmd_build(p.parse_args(["build", "--spec", str(wrk / "spec_bad.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out2), "--stdlib-svg"]))
        v2 = cg.read_json_strict(out2 / "validation.json")
        cases.append({
            "id": "A4_truncated_bar_entity_and_unit_guard",
            "caught_missing_entity": not v2["checkpoints"]["cp1_scientific_entities"]["pass"],
            "caught_truncated_bar": v2["checkpoints"]["cp3_data_encoding"]["truncated_bar_flags"] == 1,
            "caught_unlabeled_dim": v2["checkpoints"]["cp4_legend_annotations"]["unit_flags"] == 1,
            "pass": (not v2["checkpoints"]["cp1_scientific_entities"]["pass"]
                     and v2["checkpoints"]["cp3_data_encoding"]["truncated_bar_flags"] == 1
                     and v2["checkpoints"]["cp4_legend_annotations"]["unit_flags"] == 1),
        })

        # A5: Log10 non-positive data warning
        cg.write_text_lf(inp / "neg.csv", "x,y\n1,0.0\n2,5.0\n")
        spec_log = dict(spec, scientific_entities=[])
        spec_log["panels"] = [{"panel_id": "a", "chart_type": "line", "title": "Log", "x_label": "t", "y_label": "I", "y_scale": "log10", "source_file": "neg.csv", "x_col": "x", "series": [{"label": "s1", "y_col": "y"}]}]
        cg.write_json_lf(wrk / "spec_log.json", spec_log)
        out3 = b / "out3"
        ce.cmd_build(p.parse_args(["build", "--spec", str(wrk / "spec_log.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out3), "--stdlib-svg"]))
        v3 = cg.read_json_strict(out3 / "validation.json")
        cases.append({
            "id": "A5_log_axis_nonpositive_guard",
            "warned": any("non-positive" in w for w in v3["warnings"]),
            "pass": any("non-positive" in w for w in v3["warnings"]),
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
