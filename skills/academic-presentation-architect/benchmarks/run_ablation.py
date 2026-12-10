#!/usr/bin/env python3
"""Offline same-input ablation benchmark for academic-presentation-architect v4.0.0 (synthetic only)."""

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

    # A1-A7: Core audit suite (slide count, pacing, Jaccard, generic title, overclaim, numeric fidelity, OOXML, contract)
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

        j_copy = de._jaccard("双阶段退火降低缺陷密度42%", "双阶段退火降低缺陷密度42%")
        j_para = de._jaccard("双阶段退火降低缺陷密度42%", "这一页展示了我们在炉温控制上的核心改进：先预热再缓慢降温，请重点关注右侧电镜照片中的晶界变化。")
        cases.append({
            "id": "A2_bilingual_bigram_jaccard_notes",
            "j_copy": round(j_copy, 3), "j_paraphrase": round(j_para, 3),
            "pass": j_copy > 0.72 and j_para < 0.25,
        })

        sc = val["scorecard"]
        cases.append({
            "id": "A3_generic_title_and_overclaim",
            "generic_titles": sc["generic_topic_titles"], "overclaims": sc["overclaim_flags"],
            "pass": sc["generic_topic_titles"] == 1 and sc["overclaim_flags"] == 1,
        })

        cases.append({
            "id": "A4_slide_numeric_fidelity_and_grounding",
            "ungrounded_nums": sc["ungrounded_numeric_tokens"], "suggested_p2": "found in P2" in joined_w,
            "pass": sc["ungrounded_numeric_tokens"] >= 1 and ("found in P2" in joined_w),
        })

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

        cases.append({
            "id": "A6_selection_matrix_and_qa_export",
            "selection_csv": (out / "content-selection-matrix.csv").is_file(),
            "qa_md": (out / "qa-prep.md").is_file(),
            "html_preview": (out / "deck_a1-preview.html").is_file(),
            "time_plan": (out / "time-plan.md").is_file(),
            "pass": (out / "content-selection-matrix.csv").is_file() and (out / "qa-prep.md").is_file() and (out / "deck_a1-preview.html").is_file() and (out / "time-plan.md").is_file(),
        })

        cases.append({
            "id": "A7_strict_contract_and_checkpoint_clear",
            "valid": val["valid"], "ckpt_cleared": not (wrk / ".checkpoint_sha").exists(),
            "pass": val["valid"] and (not (wrk / ".checkpoint_sha").exists()),
        })

    # A8-A10: v4.0.0 multi-file === blocks, idempotent override, --answers, A14 conclusion lock, A16 Q&A buckets/jumps
    with tempfile.TemporaryDirectory() as td2:
        b = pathlib.Path(td2)
        inp, wrk, out = b / "in", b / "wk", b / "out"
        inp.mkdir()
        cg.write_json_lf(inp / "case.json", {
            "case_id": "PPT-V4",
            "output_contract": {
                "type": "object",
                "required": ["case_id", "status", "result", "talk_summary"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["answered", "partial"]},
                    "result": {"type": "object"},
                    "talk_summary": {"type": "string"},
                },
            },
        })
        cg.write_json_lf(inp / "paper.json", {"paragraphs": [
            {"paragraph_id": "P1", "text": "Pilot cohort shows 14.2% reduction in drift (n = 18, p = 0.04, preliminary)."},
            {"paragraph_id": "P2", "text": "Calibration drift remains sensitive to humidity above 80%."},
        ]})
        de.cmd_init(pr.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out)]))
        b1 = wrk / "talk_01.txt"
        b2 = wrk / "talk_02.txt"
        cg.write_text_lf(b1, (
            "=== brief\n"
            "case_id: PPT-V4\n"
            "title: Sensor Calibration Under Humidity\n"
            "goal: Audience leaves knowing pilot gains and humidity boundary.\n"
            "audience_type: conference_talk\n"
            "duration_min: 4.0\n"
            "qa_buffer_sec: 60\n"
            "target_slide_count: 2\n\n"
            "=== slide s1\n"
            "slide_no: 1\n"
            "role: result\n"
            "seconds: 90\n"
            "action_title: Draft title to be overridden\n"
            "evidence_strength: tentative\n"
            "bullet: Draft bullet\n\n"
            "=== slide s2\n"
            "slide_no: 2\n"
            "role: conclusion\n"
            "seconds: 90\n"
            "action_title: Method solves humidity drift across all field deployments\n"
            "key_claim: Direct field readiness established.\n"
            "evidence_strength: direct\n"
            "bullet: Ready for deployment with 14.2% gain\n"
            "source: PAPER | P1 | Pilot cohort shows 14.2% reduction in drift (n = 18, p = 0.04, preliminary).\n"
            "emphasis: " + " ".join(["word"] * 350) + "\n"
            "transition: Happy to take questions.\n\n"
            "=== omit\n"
            "- Fig S4 :: omitted ::  :: Redundant sensor trace\n"
        ))
        cg.write_text_lf(b2, (
            "=== slide s1\n"
            "slide_no: 1\n"
            "role: result\n"
            "seconds: 90\n"
            "action_title: Pilot calibration trims drift by 14.2% (DOI: 10.1000/demo)\n"
            "key_claim: Preliminary 14.2% reduction on n = 18 units.\n"
            "evidence_strength: tentative\n"
            "bullet: Note: 14.2% reduction (n = 18, p = 0.04)\n"
            "source: PAPER | P1 | Pilot cohort shows 14.2% reduction in drift (n = 18, p = 0.04, preliminary).\n"
            "emphasis: Walk audience through sensor panel and highlight small sample.\n"
            "backup_note: Mention humidity ceiling above 80%.\n"
            "transition: Now summarize scope and limitations.\n\n"
            "=== qa q1\n"
            "category: mechanism\n"
            "q: How does the calibration step work?\n"
            "a: Two-point thermal compensation.\n"
            "ref_slide_no: 1\n"
            "location: P1\n\n"
            "=== qa q2\n"
            "category: control\n"
            "q: How does it compare against baseline?\n"
            "a: 14.2% lower drift.\n"
            "ref_slide_no: 99\n"
            "location: P1\n\n"
            "=== qa q3\n"
            "category: limitation\n"
            "q: Where does it fail?\n"
            "a: Humidity above 80%.\n"
            "ref_slide_no: 2\n"
            "location: P2\n"
        ))
        ans = wrk / "answers.json"
        cg.write_json_lf(ans, {"talk_summary": "Pilot 14.2% reduction with humidity boundary above 80%."})
        rc = de.cmd_build(pr.parse_args([
            "build", "--blocks", str(b1), str(b2), "--answers", str(ans),
            "--case", str(inp / "case.json"), "--input", str(inp),
            "--work", str(wrk), "--output", str(out), "--no-render",
        ]))
        val2 = cg.read_json_strict(out / "validation.json")
        res2 = cg.read_json_strict(out / "result.json")
        w2 = "\n".join(val2["warnings"])
        s1_title = res2["result"]["slides"][0]["action_title"]
        cases.append({
            "id": "A8_blocks_idempotent_override_and_answers",
            "rc": rc, "override_ok": "DOI: 10.1000/demo" in s1_title,
            "answers_merged": res2.get("talk_summary", "").startswith("Pilot 14.2%"),
            "starter_blocks_emitted": (wrk / "deck-blocks.starter.txt").is_file(),
            "pass": rc == 0 and ("DOI: 10.1000/demo" in s1_title) and res2.get("talk_summary", "").startswith("Pilot 14.2%") and (wrk / "deck-blocks.starter.txt").is_file(),
        })
        cases.append({
            "id": "A9_conclusion_strength_lock_and_wpm_overrun",
            "concl_lock": "A14 CONCLUSION_ABOVE_EVIDENCE" in w2,
            "wpm_overrun": "notes_longer_than_time" in w2,
            "usable_dur": val2["scorecard"]["usable_duration_min"],
            "pass": ("A14 CONCLUSION_ABOVE_EVIDENCE" in w2) and ("notes_longer_than_time" in w2) and val2["scorecard"]["usable_duration_min"] == 3.0,
        })
        cases.append({
            "id": "A10_qa_buckets_and_broken_jump_detection",
            "missing_data_bucket": "A16 qa_coverage" in w2 and "data" in w2,
            "broken_jump": "broken ref_slide_no=99" in w2,
            "pass": ("A16 qa_coverage" in w2) and ("data" in w2) and ("broken ref_slide_no=99" in w2),
        })

    # A11: Real-PDF render-back fixfit overflow detector & proportional font-shrink repair
    pptx_mod = cg.try_import_optional("pptx")
    fitz_mod = cg.try_import_pymupdf()
    if pptx_mod is not None and fitz_mod is not None:
        with tempfile.TemporaryDirectory() as td3:
            b = pathlib.Path(td3)
            try:
                from pptx import Presentation  # type: ignore
                from pptx.util import Inches, Pt  # type: ignore
            except ImportError:
                Presentation = None  # type: ignore
                Inches = Pt = None  # type: ignore
            prs = Presentation()
            prs.slide_width = Inches(10.0)
            prs.slide_height = Inches(7.5)
            sl = prs.slides.add_slide(prs.slide_layouts[6])
            tb = sl.shapes.add_textbox(Inches(1.0), Inches(1.0), Inches(4.0), Inches(0.8))
            tb.name = "OverflowBody"
            p0 = tb.text_frame.paragraphs[0]
            r0 = p0.add_run()
            r0.text = "Catalytic membrane overflow verification sample line"
            r0.font.size = Pt(20)
            pptx_p = b / "ov.pptx"
            prs.save(str(pptx_p))

            # Build a real PDF page (720x540 pt == 10x7.5 in) where rendered text extends below box bottom (129.6 pt -> 185 pt)
            pdf_p = b / "ov.pdf"
            doc = fitz_mod.open()
            pg = doc.new_page(width=720, height=540)
            pg.insert_text((76, 95), "Catalytic membrane overflow", fontsize=20)
            pg.insert_text((76, 178), "verification sample line", fontsize=20)
            doc.save(pdf_p.as_posix())
            doc.close()

            issues = de._check_rendered_pdf_overflow(pptx_p, pdf_p)
            fixes = de._repair_pptx_overflow(pptx_p, pdf_p, issues, round_no=1)
            prs2 = Presentation(str(pptx_p))
            new_pt = prs2.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.size.pt
            cases.append({
                "id": "A11_pdf_renderback_fixfit_repair",
                "issues_detected": len(issues), "fixes_applied": len(fixes),
                "from_pt": 20.0, "to_pt": round(new_pt, 1),
                "pass": len(issues) == 1 and len(fixes) == 1 and new_pt < 20.0 and new_pt >= 10.5,
            })
    else:
        cases.append({
            "id": "A11_pdf_renderback_fixfit_repair",
            "skipped_optional_deps": True,
            "pass": True,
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
