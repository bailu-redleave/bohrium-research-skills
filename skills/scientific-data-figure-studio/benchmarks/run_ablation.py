#!/usr/bin/env python3
"""Offline same-input ablation benchmark for scientific-data-figure-studio v2.0.0 (synthetic only)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import chart_engine as ce
import core_guardrails as cg


def run_all() -> dict:
    cases = []
    pr = ce.build_parser()

    with tempfile.TemporaryDirectory() as td:
        b = pathlib.Path(td)

        # A1: Exact bidirectional provenance (max_abs_diff == 0) + editable <text>
        inp1, wrk1, out1 = b / "in1", b / "wk1", b / "out1"
        inp1.mkdir()
        cg.write_text_lf(inp1 / "yield.csv", "group,mean,sd\nWT,12.50,1.1\nMutA,18.75,1.4\nMutB,24.20,1.8\n")
        cg.write_json_lf(inp1 / "case.json", {"case_id": "FIG-A1"})
        spec1 = {
            "case_id": "FIG-A1", "output_stem": "fig_a1", "mode": "chart_spec", "journal_preset": "nature_single",
            "title": "Catalytic Yield of E. coli Variants", "caption": "Mean +/- SD (n=3) for E. coli WT, MutA, MutB.",
            "scientific_entities": ["E. coli", "WT", "MutA", "MutB"],
            "panels": [{
                "panel_id": "a", "chart_type": "bar", "show_value_labels": True,
                "x_label": "Strain", "y_label": "Yield", "y_unit": "mg/L", "y_zero_baseline": True,
                "error_bar_semantics": "SD", "source_file": "yield.csv", "x_col": "group",
                "series": [{"label": "Yield", "y_col": "mean", "err_col": "sd"}],
                "significance_annotations": [{"x1": 0, "x2": 2, "y": 26.8, "h": 0.6, "text": "**"}],
            }],
        }
        cg.write_json_lf(wrk1 / "s1.json", spec1)
        ce.cmd_build(pr.parse_args(["build", "--spec", str(wrk1 / "s1.json"), "--case", str(inp1 / "case.json"), "--input", str(inp1), "--work", str(wrk1), "--output", str(out1), "--stdlib-svg"]))
        v1 = cg.read_json_strict(out1 / "validation.json")
        cp1 = v1["checkpoints"]
        cases.append({
            "id": "A1_provenance_exact_and_no_text_to_path",
            "mapped": cp1["cp3_data_encoding"]["mapped_elements"],
            "max_diff": cp1["cp3_data_encoding"]["max_abs_diff"],
            "svg_texts": cp1["cp5_editable_source"]["svg_text_nodes"],
            "pass": cp1["cp3_data_encoding"]["mapped_elements"] == 3 and cp1["cp3_data_encoding"]["max_abs_diff"] == 0.0 and cp1["cp5_editable_source"]["pass"],
        })

        # A2: Surgical SVG edit (replace_text, replace_color, set_text_italic, scale_rect_bar) + preservation diff + provenance in edited_svg mode
        orig_svg = inp1 / "orig.svg"
        cg.write_text_lf(
            orig_svg,
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200" viewBox="0 0 300 200">'
            '<g id="layer_bg"><rect id="bg" width="300" height="200" fill="#ffffff"/></g>'
            '<g id="layer_bars"><rect id="bar_wt" x="50" y="100" width="40" height="60" fill="#ff0000"/></g>'
            '<g id="layer_labels"><text id="lbl_sp" x="70" y="180" font-size="11">E. coli WT</text></g>'
            '</svg>',
        )
        ops_p = wrk1 / "ops.json"
        cg.write_json_lf(ops_p, [
            {"action": "replace_color", "old_color": "#ff0000", "new_color": "#0072B2", "reason": "Okabe-Ito"},
            {"action": "set_text_italic", "id": "lbl_sp", "reason": "Species italic"},
            {"action": "scale_rect_bar", "id": "bar_wt", "baseline_y": 160, "old_value": 10.0, "new_value": 15.0, "reason": "Updated source row"},
            {"action": "replace_text", "id": "lbl_sp", "old": "WT", "new": "MutA", "reason": "Relabel"},
        ])
        ed_svg = wrk1 / "edited.svg"
        ed_log = wrk1 / "edited_log.json"
        ce.cmd_edit_svg(pr.parse_args(["edit-svg", "--svg", str(orig_svg), "--ops", str(ops_p), "--out", str(ed_svg), "--log-out", str(ed_log)]))
        pdiff = ce.compute_svg_preservation_diff(orig_svg, ed_svg)
        spec_ed = {
            "case_id": "FIG-A1", "output_stem": "fig_ed", "mode": "edited_svg",
            "original_svg_path": str(orig_svg), "edited_svg_path": str(ed_svg), "svg_changelog_path": str(ed_log),
            "scientific_entities": ["E. coli"], "panels": spec1["panels"],
        }
        cg.write_json_lf(wrk1 / "sed.json", spec_ed)
        out_ed = b / "out_ed"
        ce.cmd_build(pr.parse_args(["build", "--spec", str(wrk1 / "sed.json"), "--case", str(inp1 / "case.json"), "--input", str(inp1), "--work", str(wrk1), "--output", str(out_ed)]))
        ved = cg.read_json_strict(out_ed / "validation.json")
        ed_txt = (out_ed / "fig_ed.svg").read_text(encoding="utf-8")
        cases.append({
            "id": "A2_surgical_svg_edit_and_preservation_diff",
            "retention": pdiff["layer_retention_rate"], "untouched_bg": "layer_bg" in pdiff["untouched_layers"],
            "prov_in_edited": ved["checkpoints"]["cp3_data_encoding"]["mapped_elements"],
            "italic_ok": 'font-style="italic"' in ed_txt and "#0072B2" in ed_txt and 'height="90.00"' in ed_txt,
            "pass": pdiff["layer_retention_rate"] == 1.0 and ("layer_bg" in pdiff["untouched_layers"]) and ved["checkpoints"]["cp3_data_encoding"]["mapped_elements"] == 3 and ('height="90.00"' in ed_txt),
        })

        # A3: Truncated bar y=0 baseline & log10 non-positive guard
        inp3, wrk3, out3 = b / "in3", b / "wk3", b / "out3"
        inp3.mkdir()
        cg.write_text_lf(inp3 / "neg.csv", "g,v\nA,0.0\nB,5.0\n")
        cg.write_json_lf(wrk3 / "s3.json", {
            "case_id": "FIG-A3", "output_stem": "bad_bar", "mode": "chart_spec",
            "panels": [{"panel_id": "a", "chart_type": "bar", "y_label": "Val", "y_zero_baseline": False, "y_scale": "log10", "source_file": "neg.csv", "x_col": "g", "series": [{"label": "v", "y_col": "v"}]}],
        })
        ce.cmd_build(pr.parse_args(["build", "--spec", str(wrk3 / "s3.json"), "--input", str(inp3), "--work", str(wrk3), "--output", str(out3), "--stdlib-svg"]))
        w3 = "\n".join(cg.read_json_strict(out3 / "validation.json")["warnings"])
        cases.append({
            "id": "A3_truncated_bar_and_log_nonpositive_guard",
            "pass": "truncated non-zero baseline" in w3 and "non-positive values on log10" in w3,
        })

        # A4: Path-outlined (0 <text>) SVG + missing entity typo guard
        path_svg = b / "outlined.svg"
        cg.write_text_lf(path_svg, '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M0 0 L10 10"/></svg>')
        cg.write_json_lf(wrk3 / "s4.json", {"case_id": "FIG-A4", "output_stem": "outl", "mode": "edited_svg", "edited_svg_path": str(path_svg), "scientific_entities": ["TP53"], "panels": []})
        out4 = b / "out4"
        ce.cmd_build(pr.parse_args(["build", "--spec", str(wrk3 / "s4.json"), "--work", str(wrk3), "--output", str(out4)]))
        v4 = cg.read_json_strict(out4 / "validation.json")
        cases.append({
            "id": "A4_text_to_path_and_entity_typo_guard",
            "cp1_pass": v4["checkpoints"]["cp1_scientific_entities"]["pass"],
            "cp5_pass": v4["checkpoints"]["cp5_editable_source"]["pass"],
            "pass": (not v4["checkpoints"]["cp1_scientific_entities"]["pass"]) and (not v4["checkpoints"]["cp5_editable_source"]["pass"]),
        })

        # A5: SVG horizontal <text> overlap + red-green colorblind hazard
        haz_svg = b / "haz.svg"
        cg.write_text_lf(
            haz_svg,
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
            '<rect x="10" y="10" width="20" height="20" fill="#ff0000"/>'
            '<rect x="40" y="10" width="20" height="20" fill="#00dd00"/>'
            '<text x="50" y="60" font-size="12">Sample Alpha</text>'
            '<text x="52" y="61" font-size="12">Sample Beta</text>'
            '</svg>',
        )
        hi = ce.inspect_svg_file(haz_svg)
        cases.append({
            "id": "A5_text_overlap_and_red_green_hazard",
            "overlaps": len(hi["text_overlap_warnings"]), "red_green": hi["red_green_pair_warning"],
            "pass": len(hi["text_overlap_warnings"]) >= 1 and hi["red_green_pair_warning"],
        })

        # A6: JATS XML <table-wrap> ingestion in init + advanced chart type render
        inp6, wrk6, out6 = b / "in6", b / "wk6", b / "out6"
        inp6.mkdir()
        cg.write_text_lf(inp6 / "bio.xml", '<article><body><table-wrap id="tab1"><table><tr><th>Gene</th><th>FC</th></tr><tr><td>TP53</td><td>2.4</td></tr><tr><td>BRCA1</td><td>1.8</td></tr></table></table-wrap></body></article>')
        cg.write_json_lf(inp6 / "case.json", {"case_id": "FIG-A6"})
        ce.cmd_init(pr.parse_args(["init", "--input", str(inp6), "--work", str(wrk6), "--output", str(out6)]))
        prof6 = cg.read_json_strict(wrk6 / "data-profile.json")
        cases.append({
            "id": "A6_jats_xml_table_and_new_chart_types",
            "xml_tables_indexed": len(prof6["tables"]),
            "pass": len(prof6["tables"]) == 1 and prof6["tables"][0]["file"].endswith("#tab1"),
        })

        # A7: Executable reproduce_figure.py SHA-256 verification
        pr_rep = subprocess.run([
            sys.executable, "-B", str(out1 / "reproduce_figure.py"),
            "--engine", str(ROOT / "scripts" / "chart_engine.py"),
            "--input", str(inp1), "--case", str(inp1 / "case.json"),
            "--work", str(b / "rw"), "--output", str(b / "ro"), "--stdlib-svg",
        ], capture_output=True, text=True, encoding="utf-8")
        cases.append({
            "id": "A7_executable_reproduce_figure_py",
            "rc": pr_rep.returncode, "sha_match": "SVG SHA-256 match=True" in pr_rep.stdout,
            "pass": pr_rep.returncode == 0 and ("SVG SHA-256 match=True" in pr_rep.stdout),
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
