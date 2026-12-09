#!/usr/bin/env python3
"""Offline same-input ablation benchmark for academic-presentation-architect v2.0.0 (synthetic only)."""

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


def _make_ooxml_zip(path: pathlib.Path, slide_xml: str, cx_in: float = 10.0, cy_in: float = 7.5) -> None:
    emu = 914400
    pres_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        f'<p:sldSz cx="{int(cx_in*emu)}" cy="{int(cy_in*emu)}"/>'
        '</p:presentation>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("ppt/presentation.xml", pres_xml)
        zf.writestr("ppt/slideMasters/slideMaster1.xml", "<p:sldMaster xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main'/>")
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", "<p:sldLayout xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main'><p:cSld name='Title and Content'/></p:sldLayout>")
        zf.writestr("ppt/slides/slide1.xml", slide_xml)


def run_all() -> dict:
    cases = []
    pr = de.build_parser()

    # A1: Slide count mismatch + duration pacing deviation (>12%)
    with tempfile.TemporaryDirectory() as td:
        b = pathlib.Path(td)
        inp, wrk, out = b / "in", b / "wk", b / "out"
        inp.mkdir()
        cg.write_json_lf(inp / "case.json", {"case_id": "PPT-A1"})
        cg.write_json_lf(inp / "paper.json", {"paragraphs": [
            {"paragraph_id": "P1", "text": "Our catalytic membrane improved flux by 28.4% at 350 K with p = 0.003."},
            {"paragraph_id": "P2", "text": "Stability held for 48.0 hours under continuous flow."},
        ]})
        de.cmd_init(pr.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out)]))
        spec = {
            "case_id": "PPT-A1", "output_stem": "deck_a1",
            "presentation_meta": {
                "title": "Demo", "audience_type": "conference_talk",
                "target_slide_count": 5, "target_duration_min": 10.0,
                "selection_rationale": [{"source_item": "Sec 2", "decision": "included_main", "target_slide": 1, "reason": "Core result"}],
            },
            "slides": [
                {
                    "slide_no": 1, "section": "Results", "duration_min": 3.0,
                    "action_title": "Results",  # generic topic title (A11)
                    "key_claim": "This proves conclusively that flux improves by 91.2%.",  # overclaim + numeric drift (A10, A9)
                    "evidence_strength": "tentative",
                    "bullets": ["Flux improves by 91.2% at 350 K."],
                    "speaker_notes": "Flux improves by 91.2% at 350 K.",  # copy-paste notes (A5)
                    "sources": [{"source_id": "PAPER", "location": "P1", "evidence": "Stability held for 48.0 hours"}],  # wrong para P1 -> P2 (A7)
                }
            ],
            "qa_prep": [{"q_id": "Q1", "category": "controls", "question": "Q?", "answer_points": ["A"]}],
        }
        cg.write_json_lf(wrk / "spec.json", spec)
        de.cmd_build(pr.parse_args(["build", "--spec", str(wrk / "spec.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out), "--no-render"]))
        val = cg.read_json_strict(out / "validation.json")
        joined_w = "\n".join(val["warnings"])
        cases.append({
            "id": "A1_slide_count_and_pacing",
            "caught_count": "A1 slide_count" in joined_w, "caught_pacing": "A2 pacing" in joined_w,
            "pass": "A1 slide_count" in joined_w and "A2 pacing" in joined_w,
        })

        # A2: Bilingual CJK Bigram-Jaccard notes anti-duplication (avoids single-char false overlap!)
        j_copy = de._jaccard("双阶段退火降低缺陷密度42%", "双阶段退火降低缺陷密度42%")
        j_para = de._jaccard("双阶段退火降低缺陷密度42%", "这一页展示了我们在炉温控制上的核心改进：先预热再缓慢降温，请重点关注右侧电镜照片中的晶界变化。")
        cases.append({
            "id": "A2_bilingual_bigram_jaccard_notes",
            "j_copy": round(j_copy, 3), "j_paraphrase": round(j_para, 3),
            "pass": j_copy > 0.72 and j_para < 0.25,
        })

        # A3: Generic topic-only title (A11) & tentative overclaim polarity (A10)
        sc = val["scorecard"]
        cases.append({
            "id": "A3_generic_title_and_overclaim",
            "generic_titles": sc["generic_topic_titles"], "overclaims": sc["overclaim_flags"],
            "pass": sc["generic_topic_titles"] == 1 and sc["overclaim_flags"] == 1,
        })

        # A4: Slide numeric fidelity (A9) & cross-unit suggested_location (A7)
        cases.append({
            "id": "A4_slide_numeric_fidelity_and_grounding",
            "ungrounded_nums": sc["ungrounded_numeric_tokens"], "suggested_p2": "found in P2" in joined_w,
            "pass": sc["ungrounded_numeric_tokens"] >= 1 and ("found in P2" in joined_w),
        })

        # A5: Pure-stdlib OOXML bounds & pairwise shape-overlap detector (A12)
        emu = 914400
        bad_sxml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:cSld><p:spTree>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="BoxOverflow"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{int(1*emu)}" y="{int(1*emu)}"/><a:ext cx="{int(11*emu)}" cy="{int(2*emu)}"/></a:xfrm></p:spPr><p:txBody><a:p><a:r><a:t>Wide box</a:t></a:r></a:p></p:txBody></p:sp>'
            f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="BoxOverlap"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{int(1.2*emu)}" y="{int(1.1*emu)}"/><a:ext cx="{int(3*emu)}" cy="{int(1.8*emu)}"/></a:xfrm></p:spPr><p:txBody><a:p><a:r><a:t>Collides</a:t></a:r></a:p></p:txBody></p:sp>'
            '</p:spTree></p:cSld></p:sld>'
        )
        zp = b / "bad_4_3.pptx"
        _make_ooxml_zip(zp, bad_sxml, cx_in=10.0, cy_in=7.5)
        oinfo = de.inspect_pptx_ooxml(zp)
        cases.append({
            "id": "A5_ooxml_bounds_and_overlap_detector",
            "oob": len(oinfo["oob_issues"]), "overlap": len(oinfo["overlap_issues"]),
            "pass": len(oinfo["oob_issues"]) == 1 and len(oinfo["overlap_issues"]) == 1,
        })

        # A6: Content-selection-matrix CSV, QA prep & 16:9 HTML preview exported
        cases.append({
            "id": "A6_selection_matrix_and_qa_export",
            "selection_csv": (out / "content-selection-matrix.csv").is_file(),
            "qa_md": (out / "qa-prep.md").is_file(),
            "html_preview": (out / "deck_a1-preview.html").is_file(),
            "pass": (out / "content-selection-matrix.csv").is_file() and (out / "qa-prep.md").is_file() and (out / "deck_a1-preview.html").is_file(),
        })

        # A7: Strict contract compliance & .checkpoint_sha cleared
        cases.append({
            "id": "A7_strict_contract_and_checkpoint_clear",
            "valid": val["valid"], "ckpt_cleared": not (wrk / ".checkpoint_sha").exists(),
            "pass": val["valid"] and (not (wrk / ".checkpoint_sha").exists()),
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
