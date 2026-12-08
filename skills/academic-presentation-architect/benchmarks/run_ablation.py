#!/usr/bin/env python3
"""Offline same-input ablation benchmark for academic-presentation-architect (synthetic only)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg
import deck_engine as de


def _make_minimal_pptx(path: pathlib.Path, n_slides: int = 2) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("ppt/presentation.xml", '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:sldSz cx="12192000" cy="6858000"/></p:presentation>')
        zf.writestr("ppt/slideMasters/slideMaster1.xml", '<p:sldMaster xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>')
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", '<p:sldLayout xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld name="Title Slide"/></p:sldLayout>')
        zf.writestr("ppt/slideLayouts/slideLayout2.xml", '<p:sldLayout xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld name="Title and Content"/></p:sldLayout>')
        for i in range(1, n_slides + 1):
            zf.writestr(f"ppt/slides/slide{i}.xml", f'<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:rPr typeface="Calibri"/><a:t>Starter Slide {i}</a:t></p:sld>')


def run_all() -> dict:
    cases = []
    with tempfile.TemporaryDirectory() as td:
        b = pathlib.Path(td)
        # A1: Stdlib OOXML inspection
        p_deck = b / "starter.pptx"
        _make_minimal_pptx(p_deck, 2)
        di = de.inspect_pptx_ooxml(p_deck)
        cases.append({
            "id": "A1_stdlib_ooxml_inspector",
            "valid": di["valid_ooxml"], "slides": di["slide_count"], "layouts": len(di["layouts"]), "size_in": di["slide_size_in"],
            "pass": di["valid_ooxml"] and di["slide_count"] == 2 and len(di["layouts"]) == 2 and di["slide_size_in"] == [13.33, 7.5],
        })

        # Setup workspace for A2-A5
        inp, wrk, out = b / "in", b / "wk", b / "out"
        inp.mkdir()
        cg.write_json_lf(inp / "case.json", {"case_id": "PPT-A", "output_contract": {"case_id": "k", "status": "answered|partial", "result": "o", "claims": "a", "uncertainties": "o"}})
        cg.write_json_lf(inp / "paper.json", {"paragraphs": [{"paragraph_id": "P1", "text": "CO 2 conversion achieved 88.4% selectivity over Cu-ZnO."}]})
        (inp / "fig1.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        pr = de.build_parser()
        de.cmd_init(pr.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out)]))

        # Bad spec: wrong slide count, wrong pacing, wall-of-text, copy-pasted notes, missing fig, 1 QA
        wall = " ".join(["detailedword"] * 65)
        bad_spec = {
            "case_id": "PPT-A",
            "presentation_meta": {"title": "Demo", "audience_type": "conference_talk", "target_duration_min": 10.0, "target_slide_count": 3},
            "slides": [{
                "slide_no": 1, "section": "Results", "duration_min": 4.0,
                "action_title": "Cu-ZnO gives 88.4% selectivity", "key_claim": "88.4% selectivity",
                "evidence_strength": "direct", "bullets": [wall],
                "figure_refs": ["missing_fig9.png"],
                "speaker_notes": wall,
                "sources": [{"source_id": "P", "location": "P1", "evidence": "CO2 conversion achieved 88.4% selectivity"}],
            }],
            "qa_prep": [],
        }
        cg.write_json_lf(wrk / "bad.json", bad_spec)
        de.cmd_build(pr.parse_args(["build", "--spec", str(wrk / "bad.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-render"]))
        val = cg.read_json_strict(out / "validation.json")
        sc = val["scorecard"]
        wjoin = "\n".join(val["warnings"])
        cases.append({"id": "A2_slide_count_and_pacing_guard", "caught_count": "A1 slide_count" in wjoin, "caught_pacing": "A2 pacing" in wjoin, "pass": ("A1 slide_count" in wjoin and "A2 pacing" in wjoin)})
        cases.append({"id": "A3_density_and_dup_notes_guard", "dense": sc["dense_slides_flagged"], "dup_notes": sc["duplicate_notes_slides"], "pass": sc["dense_slides_flagged"] == 1 and sc["duplicate_notes_slides"] == 1})
        cases.append({"id": "A4_jats_grounding_and_missing_fig", "ground_rate": sc["evidence_grounding_rate"], "missing_assets": sc["missing_asset_refs"], "pass": sc["evidence_grounding_rate"] == 1.0 and sc["missing_asset_refs"] == 1})
        cases.append({"id": "A5_qa_guard_and_html_preview", "qa_warned": "A8 qa_prep" in wjoin, "html_exists": (out / "presentation-preview.html").is_file(), "pass": ("A8 qa_prep" in wjoin and (out / "presentation-preview.html").is_file())})

    passed = sum(1 for c in cases if c["pass"])
    print(f"=== OFFLINE ABLATION (SYNTHETIC, NON-OFFICIAL): {passed}/{len(cases)} PASS ===")
    for c in cases:
        print(f"  [{'PASS' if c['pass'] else 'FAIL'}] {c['id']}: {json.dumps({k: v for k, v in c.items() if k not in ('id', 'pass')}, ensure_ascii=False)}")
    if passed != len(cases):
        raise SystemExit(1)
    return {"passed": passed, "total": len(cases)}


if __name__ == "__main__":
    run_all()
