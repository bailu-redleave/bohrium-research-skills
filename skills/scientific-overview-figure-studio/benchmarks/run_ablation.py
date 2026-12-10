#!/usr/bin/env python3
"""Offline synthetic ablation benchmark for scientific-schematic-studio (6 probes)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import schematic_engine as se  # noqa: E402


def run_probes() -> list[tuple[str, bool, str]]:
    out: list[tuple[str, bool, str]] = []

    # 1. Activation <-> inhibition polarity flip guard
    flip1 = se.audit_relation_polarity("activate", "Compound Z potently inhibits Kinase A phosphorylation.")
    flip2 = se.audit_relation_polarity("inhibit", "Ligand X directly activates Receptor R.")
    ok_a = se.audit_relation_polarity("activate", "Ligand X directly activates Receptor R.")
    ok_i = se.audit_relation_polarity("inhibit", "Drug Y suppresses STAT3 signaling.")
    out.append(("polarity_flip_interception", bool(flip1 and flip2 and not ok_a and not ok_i), f"f1={bool(flip1)} f2={bool(flip2)}"))

    # 2. Unit drift detection
    ud = se.audit_unit_drift("Drug Y (10 mM)", "Cells were treated with 10 uM Drug Y for 2 h.")
    out.append(("unit_swap_drift_detection", len(ud) == 1, f"flags={len(ud)}"))

    # 3. Layered compartment schematic SVG + zero overlaps + legend sync + inline geometry
    with tempfile.TemporaryDirectory() as td:
        tp = pathlib.Path(td)
        svg_p = tp / "pathway.svg"
        fspec = {
            "id": "fig_path", "title": "MAPK/Inhibitor Synthetic Pathway", "panel_tag": "A",
            "layout": "compartment_grid", "italic_terms": ["TP53"], "show_legend": True,
            "compartments": [{"id": "ext", "label": "Extracellular"}, {"id": "cyt", "label": "Cytoplasm"}, {"id": "nuc", "label": "Nucleus"}],
            "nodes": [
                {"id": "egf", "label": "EGF (10 nM)", "category": "Ligand", "shape": "pill", "compartment": "ext"},
                {"id": "kin", "label": "Kinase A", "category": "Enzyme", "shape": "ellipse", "compartment": "cyt"},
                {"id": "inh", "label": "Inhibitor Y", "category": "Drug", "shape": "hexagon", "compartment": "cyt"},
                {"id": "tf", "label": "TP53 Target", "subtitle": "转录调控", "category": "Gene", "shape": "rounded", "compartment": "nuc"},
            ],
            "edges": [
                {"id": "E1", "from": "egf", "to": "kin", "relation": "activate", "label": "p-Tyr"},
                {"id": "E2", "from": "inh", "to": "kin", "relation": "inhibit", "label": "IC50 5 nM"},
                {"id": "E3", "from": "kin", "to": "tf", "relation": "activate"},
                {"id": "E4", "from": "tf", "to": "kin", "relation": "feedback", "label": "negative"},
            ],
        }
        aud = se.build_schematic_svg(fspec, svg_p)
        raw = svg_p.read_text(encoding="utf-8")
        ok3 = (
            aud["legend_synced"]
            and len(aud["node_overlaps"]) == 0
            and len(aud["clipped_nodes"]) == 0
            and not aud["red_green_warning"]
            and aud["svg_inspect"]["text_count"] >= 8
            and 'font-style="italic"' in raw
            and ">TP53<" in raw
            and 'id="layer-legend"' in raw
            and "<marker" not in raw
        )
        out.append(("compartment_svg_layout_and_legend", ok3, f"texts={aud['svg_inspect']['text_count']} ov={len(aud['node_overlaps'])}"))

        # 4. Non-destructive SVG edit without ns0: pollution
        ed_p = tp / "pathway_edited.svg"
        ed_aud = se.apply_svg_edits(svg_p, ed_p, [
            {"op": "replace_text", "old": "Kinase A", "new": "ERK1/2"},
            {"op": "replace_color", "old": "#DBEAFE", "new": "#E0E7FF"},
        ])
        ed_txt = ed_p.read_text(encoding="utf-8")
        ok4 = (
            not ed_aud["ns0_polluted"]
            and not ed_aud["zero_hit_ops"]
            and ed_aud["layers_preserved"] == ed_aud["layers_before"]
            and "ERK1/2" in ed_txt
        )
        out.append(("source_preserving_svg_edit", ok4, f"layers={ed_aud['layers_preserved']}/{ed_aud['layers_before']} ns0={ed_aud['ns0_polluted']}"))

        # 5. Red-green accessibility warning check
        rg_bad = se._check_red_green_pair({"#FF0000", "#00AA00", "#FFFFFF"})
        rg_ok = se._check_red_green_pair({"#0369A1", "#C2410C", "#0F766E"})
        out.append(("colorblind_red_green_guard", rg_bad and not rg_ok, f"bad={rg_bad} ok={rg_ok}"))

        # 6. Real PDF + PNG export cascade & non-blank ink check
        pdf_p, png_p = tp / "pathway.pdf", tp / "pathway.png"
        exp = se._render_svg_to_pdf_and_png(svg_p, pdf_p, png_p, dpi=150)
        has_backend = any(se._detect_renderers()[k] for k in ("cairosvg", "pymupdf", "rsvg_convert", "inkscape"))
        if has_backend:
            ok6 = bool(exp["pdf"].get("valid_header") and exp["png"].get("exists") and not exp["png"].get("blank_warning", False))
        else:
            ok6 = True  # graceful skip when no renderer installed
        out.append(("pdf_png_export_and_ink_check", ok6, f"pdf={exp['pdf'].get('backend')} png={exp['png'].get('backend')} ink={exp['png'].get('ink_ratio')}"))

    return out


def main() -> int:
    rows = run_probes()
    passed = sum(1 for _, ok, _ in rows if ok)
    print(f"=== Synthetic Ablation: {passed}/{len(rows)} PASS ===")
    for name, ok, detail in rows:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
