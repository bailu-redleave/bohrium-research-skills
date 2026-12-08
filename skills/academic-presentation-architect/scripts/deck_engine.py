#!/usr/bin/env python3
"""Unified deterministic engine for Evidence-Based Academic Presentations (challenge-20870c35).

Commands:
  1. init  : Index case.json, source documents/tables/figures, existing PPTX/POTX master templates or
             starting decks (pure-stdlib OOXML ZIP/XML inspection of masters, layouts, slides, notes,
             fonts, and dimensions!), probe python-pptx / LibreOffice / pdftoppm / PyMuPDF; write
             case-brief.md, deck-spec.starter.json, and early honest partial checkpoint.
  2. build : Create or adapt a master/layout-bound editable PPTX (via python-pptx when installed, or
             pure-stdlib OOXML surgical edit / HTML-SVG slide preview fallback), render real PDF/PNG
             slide previews via LibreOffice + pdftoppm/PyMuPDF when available, run 8-point presentation
             & fidelity audit (slide count, duration pacing, unique action-title, text density, notes
             anti-duplication Jaccard check, 5-level lossless evidence grounding, asset binding, Q&A
             prep coverage), export slide-evidence-map.csv, speaker-notes.md, qa-prep.md, deck-audit.md,
             validation.json, and contract-compliant result.json.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import html
import json
import math
import pathlib
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    try_import_optional,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

AUDIENCE_PROFILES: dict[str, dict[str, Any]] = {
    "group_meeting":      {"bg_pct": "10-15%", "method_pct": "35%", "results_pct": "35%", "limits_pct": "15%", "max_words": 75, "tone": "technical_candid"},
    "thesis_defense":     {"bg_pct": "15-20%", "method_pct": "25%", "results_pct": "35%", "limits_pct": "20%", "max_words": 65, "tone": "rigorous_defensive"},
    "grant_review":       {"bg_pct": "25%",    "method_pct": "25%", "results_pct": "30%", "limits_pct": "20%", "max_words": 55, "tone": "impact_and_feasibility"},
    "conference_talk":    {"bg_pct": "20%",    "method_pct": "20%", "results_pct": "45%", "limits_pct": "15%", "max_words": 50, "tone": "crisp_storyline"},
    "cross_disciplinary": {"bg_pct": "30%",    "method_pct": "20%", "results_pct": "35%", "limits_pct": "15%", "max_words": 50, "tone": "accessible_glossary"},
}
EVIDENCE_STRENGTHS = {"direct", "secondary", "tentative", "synthesis", "background", "not_reported"}
STRENGTH_ALIASES = {
    "strong": "direct", "author_result": "direct", "observed": "direct", "measured": "direct",
    "cited": "secondary", "literature": "secondary", "moderate": "direct",
    "weak": "tentative", "hypothesis": "tentative", "inferred": "tentative", "preliminary": "tentative",
    "summary": "synthesis", "context": "background", "unknown": "not_reported",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".svg", ".gif", ".bmp", ".tif", ".tiff"}


def _xml_text(raw: bytes) -> str:
    try:
        root = ET.fromstring(raw)
        parts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
        return " ".join(parts)
    except Exception:
        return ""


def inspect_pptx_ooxml(path: pathlib.Path) -> dict[str, Any]:
    """Pure-stdlib OOXML ZIP/XML inspector for .pptx / .potx templates and starting decks."""
    info: dict[str, Any] = {
        "file": path.name, "bytes": path.stat().st_size, "sha256": sha256_file(path),
        "valid_ooxml": False, "slide_count": 0, "slides": [], "layouts": [],
        "master_count": 0, "media_count": 0, "notes_count": 0, "slide_size_in": None,
        "fonts_used": [], "error": None,
    }
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            info["valid_ooxml"] = "ppt/presentation.xml" in names
            if "ppt/presentation.xml" in names:
                proot = ET.fromstring(zf.read("ppt/presentation.xml"))
                for el in proot.iter():
                    if el.tag.endswith("}sldSz"):
                        cx = int(el.attrib.get("cx", 0))
                        cy = int(el.attrib.get("cy", 0))
                        if cx > 0 and cy > 0:
                            info["slide_size_in"] = [round(cx / 914400.0, 2), round(cy / 914400.0, 2)]
            masters = sorted(n for n in names if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml", n))
            layouts = sorted(
                (n for n in names if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", n)),
                key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)),  # type: ignore
            )
            slide_files = sorted(
                (n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)),  # type: ignore
            )
            notes_files = sorted(n for n in names if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n))
            media_files = sorted(n for n in names if n.startswith("ppt/media/"))
            info["master_count"] = len(masters)
            info["media_count"] = len(media_files)
            info["notes_count"] = len(notes_files)
            layout_names = []
            for li, ln in enumerate(layouts):
                try:
                    lroot = ET.fromstring(zf.read(ln))
                    csld = next((e for e in lroot.iter() if e.tag.endswith("}cSld")), None)
                    nm = csld.attrib.get("name", f"Layout_{li}") if csld is not None else f"Layout_{li}"
                except Exception:
                    nm = f"Layout_{li}"
                layout_names.append({"index": li, "file": ln, "name": nm})
            info["layouts"] = layout_names
            fonts: set[str] = set()
            slides_summary = []
            for si, sn in enumerate(slide_files, 1):
                raw = zf.read(sn)
                txt = _xml_text(raw)
                for m in re.finditer(r'typeface="([^"]+)"', raw.decode("utf-8", errors="ignore")):
                    if not m.group(1).startswith("+"):
                        fonts.add(m.group(1))
                slides_summary.append({"slide_no": si, "file": sn, "word_count": len(txt.split()), "preview": txt[:140]})
            info["slide_count"] = len(slides_summary)
            info["slides"] = slides_summary
            info["fonts_used"] = sorted(fonts)[:20]
    except Exception as exc:
        info["error"] = str(exc)
    return info


def _word_count_mixed(text: str) -> int:
    """Count English words + CJK characters (~0.6 word equivalent) for bilingual slide density."""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z0-9_.-]+", text))
    return latin + int(math.ceil(cjk * 0.6))


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]", text.lower()))


def _jaccard(a: str, b: str) -> float:
    sa, sb = _token_set(a), _token_set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(1, len(sa | sb))


def _collect_text_units(input_dir: pathlib.Path) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    units: list[dict[str, Any]] = []
    fails: list[dict[str, str]] = []
    cnt = 0
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or len(p.relative_to(input_dir).parts) > 4:
            continue
        if p.name.lower() in ("case.json", "task.md"):
            continue
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        try:
            if ext == ".json":
                obj = read_json_strict(p)
                paras = obj.get("paragraphs") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
                if isinstance(paras, list):
                    for item in paras:
                        if isinstance(item, dict):
                            t = item.get("text") or item.get("content") or item.get("body")
                            if isinstance(t, str) and t.strip():
                                cnt += 1
                                pid = str(item.get("paragraph_id") or item.get("id") or f"{p.stem}-P{cnt:03d}")
                                units.append({"paragraph_id": pid, "source_file": rel, "section": str(item.get("section", "")), "text": t.strip()})
            elif ext in (".md", ".txt"):
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
                for blk in re.split(r"\n\s*\n", txt):
                    if blk.strip():
                        cnt += 1
                        units.append({"paragraph_id": f"{p.stem}-P{cnt:03d}", "source_file": rel, "section": "text", "text": blk.strip()})
            elif ext == ".pdf":
                fitz_mod = try_import_pymupdf()
                if fitz_mod is not None:
                    doc = fitz_mod.open(p.as_posix())
                    for pno in range(len(doc)):
                        pt = (doc[pno].get_text("text") or "").strip()
                        if pt:
                            cnt += 1
                            units.append({"paragraph_id": f"{p.stem}-p{pno+1}", "source_file": rel, "section": f"page_{pno+1}", "text": pt})
                    doc.close()
                else:
                    fails.append({"file": rel, "error": "pdf_detected_pymupdf_unavailable"})
        except Exception as exc:
            fails.append({"file": rel, "error": str(exc)})
    return units, fails


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else (input_dir / "case.json")
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj: dict[str, Any] = {}
    parse_failures: list[dict[str, str]] = []
    if case_path.is_file():
        try:
            loaded = read_json_strict(case_path)
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception as exc:
            parse_failures.append({"file": case_path.name, "error": str(exc)})

    all_files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 4) if input_dir.is_dir() else []
    decks = []
    images = []
    for p in all_files:
        rel = p.relative_to(input_dir).as_posix()
        ext = p.suffix.lower()
        if ext in (".pptx", ".potx"):
            di = inspect_pptx_ooxml(p)
            di["rel_path"] = rel
            di["abs_path"] = p.as_posix()
            di["role_guess"] = "template" if (di["slide_count"] <= 1 or "template" in rel.lower() or ext == ".potx") else "starting_deck"
            decks.append(di)
        elif ext in IMAGE_EXTS:
            images.append({"rel_path": rel, "abs_path": p.as_posix(), "bytes": p.stat().st_size, "sha256": sha256_file(p)})

    units, u_fails = _collect_text_units(input_dir)
    parse_failures.extend(u_fails)

    env_info = {
        "python_pptx": try_import_optional("pptx") is not None,
        "libreoffice": (shutil.which("soffice") or shutil.which("libreoffice")) is not None,
        "pdftoppm": shutil.which("pdftoppm") is not None,
        "pymupdf": try_import_pymupdf() is not None,
        "pillow": try_import_optional("PIL.Image") is not None,
    }

    tmpl = next((d for d in decks if d["role_guess"] == "template"), None)
    start_deck = next((d for d in decks if d["role_guess"] == "starting_deck"), None)
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)

    idx_obj = {
        "case_id": case_obj.get("case_id", "UNKNOWN"),
        "decks": decks,
        "template_guess": tmpl["rel_path"] if tmpl else None,
        "starting_deck_guess": start_deck["rel_path"] if start_deck else None,
        "images": images,
        "unit_count": len(units),
        "units": units,
        "parse_failures": parse_failures,
        "env": env_info,
        "status_enum": status_enum,
    }
    write_json_lf(work_dir / "material-index.json", idx_obj)

    brief = [
        f"# Presentation Case Brief — `{idx_obj['case_id']}`",
        f"- **Decks/Templates Found**: {len(decks)} (template=`{idx_obj['template_guess']}`, starting_deck=`{idx_obj['starting_deck_guess']}`)",
        f"- **Supplied Figures/Images**: {len(images)} | **Text Units**: {len(units)}",
        f"- **Runtime Tools**: `{env_info}`",
        f"- **Allowed `status` enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
    ]
    for d in decks:
        lay_s = ", ".join(f"{x['index']}:{x['name']}" for x in d["layouts"][:8])
        brief.append(f"\n## `{d['rel_path']}` (`{d['role_guess']}`, slides={d['slide_count']}, size={d['slide_size_in']} in, notes={d['notes_count']})\n- Layouts: {lay_s}")
        for sl in d["slides"][:15]:
            brief.append(f"  - Slide {sl['slide_no']} ({sl['word_count']}w): {sl['preview']}")
    if images:
        brief.append("\n## Available Figures")
        for im in images[:20]:
            brief.append(f"- `{im['rel_path']}` ({im['bytes']} B)")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    starter = {
        "case_id": idx_obj["case_id"],
        "status": map_status_to_enum("answered" if (units or decks) else "partial", status_enum),
        "output_stem": "presentation",
        "template_pptx": (tmpl["abs_path"] if tmpl else (start_deck["abs_path"] if start_deck else None)),
        "edit_mode": "adapt_existing" if start_deck else ("from_template" if tmpl else "from_scratch"),
        "existing_pptx_passthrough": None,
        "presentation_meta": {
            "title": "TODO: Presentation Title",
            "subtitle": "TODO: Venue / Date / Authors",
            "goal_statement": "TODO: Concrete goal this talk must achieve",
            "audience_type": "conference_talk",
            "audience_description": "TODO: Prior knowledge, priorities, expected objections",
            "target_duration_min": 12.0,
            "target_slide_count": None,
            "narrative_arc": "Problem -> Gap -> Method -> Key Evidence -> Limitations -> Conclusion -> Backup Q&A",
            "selection_rationale": [],
        },
        "slides": [
            {
                "slide_no": 1,
                "section": "Title",
                "layout_index": 0,
                "is_backup": False,
                "duration_min": 0.5,
                "action_title": "TODO: Unique takeaway title for slide 1",
                "key_claim": "TODO: Single core claim",
                "evidence_strength": "background",
                "bullets": ["TODO: concise point"],
                "figure_refs": [],
                "speaker_notes": "TODO: Natural spoken remarks distinct from slide bullets, with transition cue.",
                "sources": [],
            }
        ],
        "qa_prep": [
            {
                "q_id": "Q1",
                "category": "methodology|data|controls|limitations",
                "question": "TODO: Anticipated probing question",
                "answer_points": ["TODO: Concise evidence-backed response"],
                "ref_slide_no": 1,
                "backup_slide_no": None,
                "source_id": "PAPER",
                "location": "",
                "evidence": "",
            }
        ],
        "change_log": [],
        "uncertainties": {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": [
            {"item": f["file"], "detail": f["error"]} for f in parse_failures
        ]},
    }
    write_json_lf(work_dir / "deck-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": idx_obj["case_id"],
        "status": map_status_to_enum("partial", status_enum),
        "result": {
            "stage": "early_checkpoint_after_init",
            "note": "Honest partial checkpoint; awaiting deck planning, PPTX build, and preview render.",
            "decks_indexed": [d["rel_path"] for d in decks],
            "images_indexed": [i["rel_path"] for i in images],
        },
        "claims": [],
        "uncertainties": starter["uncertainties"],
    }, case_obj)
    wrote = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== ACAD-PPT INIT OK | case_id={idx_obj['case_id']} ===")
    print(f"Decks/Templates: {len(decks)} | Images: {len(images)} | Text units: {len(units)} | Failures: {len(parse_failures)}")
    print(f"Tools: python_pptx={env_info['python_pptx']} libreoffice={env_info['libreoffice']} pdftoppm={env_info['pdftoppm']} pymupdf={env_info['pymupdf']}")
    print(f"Early checkpoint written: {wrote} -> {output_dir / 'result.json'}")
    print(f"Next: inspect {work_dir / 'case-brief.md'}, draft deck-spec.json & answer.md, then run `build`.")
    return 0


def _build_pptx_python_pptx(spec: dict[str, Any], out_pptx: pathlib.Path, input_dir: pathlib.Path | None) -> tuple[bool, str | None]:
    pptx_mod = try_import_optional("pptx")
    if pptx_mod is None:
        return False, "python_pptx_unavailable"
    try:
        from pptx import Presentation  # type: ignore
        from pptx.dml.color import RGBColor  # type: ignore
        from pptx.util import Inches, Pt  # type: ignore

        tmpl = spec.get("template_pptx")
        edit_mode = str(spec.get("edit_mode", "from_scratch"))
        if tmpl and pathlib.Path(tmpl).is_file():
            prs = Presentation(tmpl)
            if edit_mode == "from_template":
                # Keep master & layouts, drop placeholder starter slides cleanly
                sld_id_lst = prs.slides._sldIdLst
                for s_id in list(sld_id_lst):
                    rId = s_id.rId
                    prs.part.drop_rel(rId)
                    sld_id_lst.remove(s_id)
        else:
            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)

        slides_spec = spec.get("slides") or []
        use_adapt = bool(tmpl and pathlib.Path(tmpl).is_file() and edit_mode == "adapt_existing" and len(prs.slides) > 0)
        n_layouts = len(prs.slide_layouts)

        for idx_s, sd in enumerate(slides_spec):
            if use_adapt and idx_s < len(prs.slides):
                slide = prs.slides[idx_s]
            else:
                li = int(sd.get("layout_index", 0 if idx_s == 0 else min(1, n_layouts - 1)))
                li = max(0, min(li, n_layouts - 1))
                slide = prs.slides.add_slide(prs.slide_layouts[li])

            title_txt = str(sd.get("action_title") or sd.get("title") or f"Slide {idx_s + 1}")
            if slide.shapes.title is not None:
                slide.shapes.title.text = title_txt
            elif not use_adapt:
                tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.35), Inches(12.1), Inches(0.85))
                p = tb.text_frame.paragraphs[0]
                p.text = title_txt
                p.font.size = Pt(22 if idx_s > 0 else 32)
                p.font.bold = True
                p.font.color.rgb = RGBColor(0x0F, 0x29, 0x42)

            bullets = [str(b) for b in (sd.get("bullets") or []) if str(b).strip()]
            fig_refs = [str(f) for f in (sd.get("figure_refs") or []) if str(f).strip()]
            valid_img = None
            for fr in fig_refs:
                fp = pathlib.Path(fr)
                if not fp.is_file() and input_dir and (input_dir / fr).is_file():
                    fp = input_dir / fr
                if fp.is_file() and fp.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".gif"):
                    valid_img = fp
                    break

            body_ph = None
            for ph in slide.placeholders:
                if ph.placeholder_format.idx == 1:
                    body_ph = ph
                    break
            if body_ph is not None and bullets and valid_img is None:
                tf = body_ph.text_frame
                tf.clear()
                for bi, bt in enumerate(bullets):
                    para = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    para.text = bt
                    para.font.size = Pt(16)
                    para.space_after = Pt(8)
            elif bullets:
                bw = Inches(6.2) if valid_img else Inches(11.8)
                tb = slide.shapes.add_textbox(Inches(0.65), Inches(1.45), bw, Inches(4.7))
                tf = tb.text_frame
                tf.word_wrap = True
                for bi, bt in enumerate(bullets):
                    para = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    para.text = f"\u2022 {bt}"
                    para.font.size = Pt(15)
                    para.space_after = Pt(8)

            if valid_img is not None:
                slide.shapes.add_picture(str(valid_img), Inches(7.15), Inches(1.55), width=Inches(5.5))

            # Subtle slide footer with source locator & evidence strength
            srcs = sd.get("sources") or []
            loc_str = ", ".join(str(x.get("location") or x.get("source_id") or "") for x in srcs if isinstance(x, dict) and (x.get("location") or x.get("source_id")))
            footer_txt = f"Slide {sd.get('slide_no', idx_s + 1)} | {sd.get('section', '')} | Strength: {sd.get('evidence_strength', 'direct')}"
            if loc_str:
                footer_txt += f" | Source: {loc_str[:80]}"
            ftb = slide.shapes.add_textbox(Inches(0.6), Inches(6.95), Inches(12.1), Inches(0.35))
            fp_p = ftb.text_frame.paragraphs[0]
            fp_p.text = footer_txt
            fp_p.font.size = Pt(9.5)
            fp_p.font.color.rgb = RGBColor(0x55, 0x60, 0x70)

            notes_txt = str(sd.get("speaker_notes") or "").strip()
            if notes_txt:
                ns = slide.notes_slide
                ns.notes_text_frame.text = notes_txt

        out_pptx.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(out_pptx))
        return True, None
    except Exception as exc:
        return False, str(exc)


def _render_html_slide_preview(spec: dict[str, Any], out_html: pathlib.Path) -> None:
    """Pure-stdlib responsive 16:9 HTML slide deck preview with notes & source badges."""
    meta = spec.get("presentation_meta") or {}
    cards = []
    for i, sd in enumerate(spec.get("slides") or [], 1):
        bkp = ' <span class="tag bkp">BACKUP</span>' if sd.get("is_backup") else ""
        bullets_html = "".join(f"<li>{html.escape(str(b))}</li>" for b in (sd.get("bullets") or []))
        srcs = ", ".join(html.escape(str(s.get("location") or s.get("source_id") or "")) for s in (sd.get("sources") or []) if isinstance(s, dict))
        cards.append(
            f'<section class="slide"><header><span class="num">#{sd.get("slide_no", i)}</span>'
            f'<span class="sec">{html.escape(str(sd.get("section", "")))}</span>{bkp}'
            f'<span class="dur">{sd.get("duration_min", 1.0)} min</span></header>'
            f'<h2>{html.escape(str(sd.get("action_title", "")))}</h2>'
            f'<p class="claim"><strong>Claim ({html.escape(str(sd.get("evidence_strength", "")))}):</strong> {html.escape(str(sd.get("key_claim", "")))}</p>'
            f'<ul>{bullets_html}</ul>'
            f'<footer>Sources: {srcs or "none"}</footer>'
            f'<aside class="notes"><strong>Speaker Notes:</strong> {html.escape(str(sd.get("speaker_notes", "")))}</aside></section>'
        )
    doc = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(str(meta.get('title', 'Academic Presentation')))}</title>"
        "<style>body{font-family:system-ui,sans-serif;background:#eef2f6;margin:0;padding:24px;color:#111827}"
        ".slide{max-width:960px;margin:20px auto;background:#fff;border-radius:10px;padding:28px 34px;box-shadow:0 4px 16px rgba(0,0,0,.08);border-top:5px solid #0f2942}"
        "header{display:flex;gap:10px;font-size:12px;color:#4b5563;margin-bottom:8px}.dur{margin-left:auto}.tag.bkp{background:#fef3c7;color:#92400e;padding:1px 6px;border-radius:4px}"
        "h2{margin:6px 0 10px;color:#0f2942;font-size:22px}.claim{background:#f0f7ff;padding:8px 12px;border-left:3px solid #0072b2;font-size:14px}"
        "ul{line-height:1.65;font-size:16px}footer{font-size:12px;color:#6b7280;border-top:1px solid #e5e7eb;padding-top:8px;margin-top:14px}"
        ".notes{margin-top:10px;font-size:13px;background:#f9fafb;padding:10px;border-radius:6px;color:#374151}</style></head><body>"
        f"<h1 style='text-align:center;color:#0f2942'>{html.escape(str(meta.get('title', 'Academic Presentation')))}</h1>"
        + "\n".join(cards) + "</body></html>"
    )
    write_text_lf(out_html, doc)


def _render_office_previews(pptx_path: pathlib.Path, out_dir: pathlib.Path, stem: str) -> tuple[list[str], str | None]:
    """Render real PDF & PNG previews using LibreOffice + pdftoppm/PyMuPDF when installed."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return [], "libreoffice_unavailable"
    created: list[str] = []
    try:
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
            check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
        )
        pdf_p = out_dir / f"{pptx_path.stem}.pdf"
        if not pdf_p.is_file():
            return [], "libreoffice_did_not_emit_pdf"
        created.append(pdf_p.name)
        preview_dir = out_dir / "slide_previews"
        preview_dir.mkdir(exist_ok=True)
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm:
            subprocess.run(
                [pdftoppm, "-png", "-r", "150", str(pdf_p), str(preview_dir / stem)],
                check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
            )
            pngs = sorted(p.relative_to(out_dir).as_posix() for p in preview_dir.glob(f"{stem}*.png"))
            created.extend(pngs)
            return created, None
        fitz_mod = try_import_pymupdf()
        if fitz_mod is not None:
            doc = fitz_mod.open(pdf_p.as_posix())
            for pno in range(len(doc)):
                pix = doc[pno].get_pixmap(dpi=150)
                pp = preview_dir / f"{stem}_{pno+1:02d}.png"
                pix.save(pp.as_posix())
                created.append(pp.relative_to(out_dir).as_posix())
            doc.close()
            return created, None
        return created, "pdf_rendered_but_no_pdftoppm_or_pymupdf_for_png"
    except Exception as exc:
        return created, f"render_failed:{exc}"


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    case_path = pathlib.Path(args.case).resolve() if args.case else None
    input_dir = pathlib.Path(args.input).resolve() if args.input else (case_path.parent if case_path else None)
    index_path = pathlib.Path(args.index).resolve() if args.index else (work_dir / "material-index.json")
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    idx = read_json_strict(index_path) if index_path.is_file() else {"units": [], "images": []}
    case_obj = read_json_strict(case_path) if (case_path and case_path.is_file()) else None
    answer_text = pathlib.Path(args.answer_file).read_text(encoding="utf-8-sig").strip() if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""

    meta = spec.get("presentation_meta") or {}
    aud_type = str(meta.get("audience_type", "conference_talk")).lower()
    prof = AUDIENCE_PROFILES.get(aud_type, AUDIENCE_PROFILES["conference_talk"])
    max_words_slide = int(meta.get("max_words_per_slide", prof["max_words"]))
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(spec.get("output_stem") or "presentation"))

    units_by_id = {u["paragraph_id"]: u for u in idx.get("units", [])}
    avail_imgs = {im["rel_path"] for im in idx.get("images", [])} | {pathlib.Path(im["rel_path"]).name for im in idx.get("images", [])}

    slides = spec.get("slides") or []
    main_slides = [s for s in slides if not s.get("is_backup")]
    backup_slides = [s for s in slides if s.get("is_backup")]
    warnings: list[str] = []
    errors: list[str] = []
    runtime_blocked: list[dict[str, str]] = []

    # === 8-POINT DETERMINISTIC PRESENTATION AUDIT ===
    # 1. Slide count constraint
    target_sc = meta.get("target_slide_count")
    if target_sc is not None and len(main_slides) != int(target_sc):
        warnings.append(f"A1 slide_count: main slides={len(main_slides)} != target_slide_count={target_sc}")

    # 2. Duration pacing check
    target_dur = meta.get("target_duration_min")
    total_dur = round(sum(float(s.get("duration_min", 1.0)) for s in main_slides), 2)
    if target_dur is not None and float(target_dur) > 0:
        dev = abs(total_dur - float(target_dur)) / float(target_dur)
        if dev > 0.12:
            warnings.append(f"A2 pacing: sum(duration_min)={total_dur} deviates {dev:.0%} from target {target_dur} min")

    # 3-6. Per-slide title, density, speaker notes anti-copy-paste, evidence grounding, asset refs
    dense_slides = 0
    dup_notes_slides = 0
    missing_notes_slides = 0
    missing_asset_refs: list[str] = []
    seen_titles: set[str] = set()
    dup_titles = 0
    map_rows: list[dict[str, Any]] = []
    claims_out: list[dict[str, Any]] = []
    n_src_total = 0
    n_src_grounded = 0

    for i, sd in enumerate(slides, 1):
        sno = sd.get("slide_no", i)
        title = str(sd.get("action_title") or sd.get("title") or "").strip()
        tl = title.lower()
        if tl in seen_titles and tl:
            dup_titles += 1
            warnings.append(f"A3 slide {sno}: duplicate action_title {title!r}")
        seen_titles.add(tl)
        if not title or "todo" in tl:
            warnings.append(f"A3 slide {sno}: missing/placeholder action_title")

        raw_str = str(sd.get("evidence_strength") or "direct").strip().lower()
        strength = raw_str if raw_str in EVIDENCE_STRENGTHS else STRENGTH_ALIASES.get(raw_str, "direct")
        sd["evidence_strength"] = strength

        bullets = [str(b) for b in (sd.get("bullets") or [])]
        body_text = " ".join(bullets)
        wc = _word_count_mixed(body_text)
        if wc > max_words_slide and not sd.get("is_backup"):
            dense_slides += 1
            warnings.append(f"A4 slide {sno}: text density {wc} words > threshold {max_words_slide} ({aud_type})")

        notes = str(sd.get("speaker_notes") or "").strip()
        if not notes or "todo" in notes.lower():
            missing_notes_slides += 1
            warnings.append(f"A5 slide {sno}: missing speaker_notes")
        elif body_text.strip() and _jaccard(body_text, notes) > 0.72:
            dup_notes_slides += 1
            warnings.append(f"A5 slide {sno}: speaker_notes nearly identical to slide bullets (Jaccard={_jaccard(body_text, notes):.2f})")

        for fr in (sd.get("figure_refs") or []):
            frs = str(fr).replace("\\", "/")
            if avail_imgs and frs not in avail_imgs and pathlib.Path(frs).name not in avail_imgs and not pathlib.Path(frs).is_file():
                missing_asset_refs.append(f"slide {sno}:{frs}")
                warnings.append(f"A6 slide {sno}: referenced figure {frs!r} not found in supplied assets")

        srcs = sd.get("sources") or []
        if not srcs and str(sd.get("section", "")).lower() not in ("title", "cover", "outline", "agenda", "thanks", "q&a"):
            warnings.append(f"A7 slide {sno}: content slide has no source locator")
        for sref in srcs:
            if not isinstance(sref, dict):
                continue
            sid = str(sref.get("source_id") or "SOURCE")
            loc = str(sref.get("location") or sref.get("paragraph_id") or "")
            ev = str(sref.get("evidence") or sref.get("quote") or "")
            matched = False
            lvl = None
            if ev and loc in units_by_id:
                n_src_total += 1
                sn = snap_quote_5level(ev, units_by_id[loc]["text"])
                matched, lvl = sn["matched"], sn["level"]
                if matched:
                    n_src_grounded += 1
                    if sn["snapped_quote"]:
                        ev = sn["snapped_quote"]
                else:
                    warnings.append(f"A7 slide {sno}: quote did not snap verbatim inside {loc}")
            elif loc in units_by_id:
                n_src_total += 1
                n_src_grounded += 1
                matched, lvl = True, "id_verified"
            map_rows.append({
                "slide_no": sno, "is_backup": bool(sd.get("is_backup")), "section": sd.get("section", ""),
                "action_title": title, "key_claim": sd.get("key_claim", ""), "evidence_strength": strength,
                "source_id": sid, "location": loc, "evidence": ev, "matched": matched, "level": lvl or "",
            })
            claims_out.append({
                "claim_id": f"SL{sno}-{len(claims_out)+1:02d}",
                "kind": strength,
                "statement": sd.get("key_claim") or title,
                "evidence": ev,
                "source_id": sid,
                "location": f"slide:{sno} | {loc}" if loc else f"slide:{sno}",
                "matched": matched,
            })

    qa_items = spec.get("qa_prep") or []
    if len(qa_items) < 2:
        warnings.append(f"A8 qa_prep: only {len(qa_items)} anticipated Q&A item(s); recommend >= 3 covering methodology/controls/limitations")

    # Build editable PPTX + HTML preview + real PDF/PNG renders
    artifacts: list[str] = []
    pptx_out = output_dir / f"{stem}.pptx"
    pptx_ok = False
    passthrough = spec.get("existing_pptx_passthrough")
    if passthrough and pathlib.Path(passthrough).is_file():
        src_p = pathlib.Path(passthrough).resolve()
        if src_p != pptx_out:
            shutil.copy2(src_p, pptx_out)
        pptx_ok = True
        artifacts.append(pptx_out.name)
    else:
        ok, err = _build_pptx_python_pptx(spec, pptx_out, input_dir)
        if ok:
            pptx_ok = True
            artifacts.append(pptx_out.name)
        elif err:
            runtime_blocked.append({"item": pptx_out.name, "detail": err})
            warnings.append(f"PPTX generation skipped ({err}); exported structured HTML preview + Markdown notes + CSV evidence map.")

    pptx_info = inspect_pptx_ooxml(pptx_out) if pptx_ok else {"valid_ooxml": False, "slide_count": 0}
    rendered_previews: list[str] = []
    if pptx_ok and not args.no_render:
        prevs, r_err = _render_office_previews(pptx_out, output_dir, stem)
        rendered_previews.extend(prevs)
        artifacts.extend(prevs)
        if r_err:
            runtime_blocked.append({"item": "pdf_png_slide_previews", "detail": r_err})

    _render_html_slide_preview(spec, output_dir / f"{stem}-preview.html")
    artifacts.append(f"{stem}-preview.html")

    # Export slide-evidence-map.csv, speaker-notes.md, qa-prep.md
    with (output_dir / "slide-evidence-map.csv").open("w", encoding="utf-8", newline="") as fh:
        cols = ["slide_no", "is_backup", "section", "action_title", "key_claim", "evidence_strength", "source_id", "location", "evidence", "matched", "level"]
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in map_rows:
            w.writerow(r)
    artifacts.append("slide-evidence-map.csv")

    notes_md = [f"# Speaker Notes — {meta.get('title', '')}\n", f"- Audience: `{aud_type}` | Target: `{target_dur}` min | Planned: `{total_dur}` min\n"]
    for i, sd in enumerate(slides, 1):
        notes_md.append(f"## Slide {sd.get('slide_no', i)}: {sd.get('action_title', '')} ({sd.get('duration_min', 1.0)} min)")
        notes_md.append(f"- **Core Claim** (`{sd.get('evidence_strength')}`): {sd.get('key_claim', '')}")
        notes_md.append(f"\n{sd.get('speaker_notes', '').strip()}\n")
    write_text_lf(output_dir / "speaker-notes.md", "\n".join(notes_md))
    artifacts.append("speaker-notes.md")

    qa_md = [f"# Anticipated Q&A Preparation — {meta.get('title', '')}\n"]
    for q in qa_items:
        qa_md.append(f"## {q.get('q_id', 'Q')} [{q.get('category', 'general')}] {q.get('question', '')}")
        qa_md.append(f"- Ref slide: `{q.get('ref_slide_no')}` | Backup slide: `{q.get('backup_slide_no')}` | Source: `{q.get('source_id')} / {q.get('location')}`")
        for pt in (q.get("answer_points") or []):
            qa_md.append(f"  - {pt}")
        qa_md.append("")
    write_text_lf(output_dir / "qa-prep.md", "\n".join(qa_md))
    artifacts.append("qa-prep.md")

    g_rate = round(n_src_grounded / max(1, n_src_total), 4) if n_src_total else 1.0
    scorecard = {
        "main_slides": len(main_slides),
        "backup_slides": len(backup_slides),
        "planned_duration_min": total_dur,
        "target_duration_min": target_dur,
        "dense_slides_flagged": dense_slides,
        "duplicate_titles": dup_titles,
        "missing_notes_slides": missing_notes_slides,
        "duplicate_notes_slides": dup_notes_slides,
        "missing_asset_refs": len(missing_asset_refs),
        "evidence_links_total": len(map_rows),
        "evidence_grounding_rate": g_rate,
        "qa_items": len(qa_items),
        "pptx_valid_ooxml": pptx_info.get("valid_ooxml", False),
        "rendered_preview_count": len(rendered_previews),
        "warnings_count": len(warnings),
    }

    unc_raw = spec.get("uncertainties") if isinstance(spec.get("uncertainties"), dict) else {}
    uncertainties = {
        "source_gap": list(unc_raw.get("source_gap") or []),
        "human_confirmation_needed": list(unc_raw.get("human_confirmation_needed") or []),
        "runtime_blocked": list(unc_raw.get("runtime_blocked") or []) + runtime_blocked,
    }
    contract = extract_contract_schema(case_obj) if isinstance(case_obj, dict) else {}
    status_enum = parse_status_enum(contract)
    desired = str(spec.get("status") or ("answered" if slides else "partial"))
    final_status = map_status_to_enum(desired, status_enum)

    artifacts = list(dict.fromkeys(["result.json", *artifacts, "deck-audit-report.md", "validation.json"]))
    payload = adapt_result_to_contract({
        "case_id": spec.get("case_id", idx.get("case_id", "UNKNOWN")),
        "status": final_status,
        "result": {
            "presentation_meta": meta,
            "answer_markdown": answer_text,
            "slides": slides,
            "qa_prep": qa_items,
            "change_log": spec.get("change_log") or [],
            "pptx_info": pptx_info,
            "quality_scorecard": scorecard,
            "artifacts": artifacts,
        },
        "claims": claims_out,
        "uncertainties": uncertainties,
    }, case_obj)

    res_path = output_dir / "result.json"
    write_json_lf(res_path, payload)
    clear_checkpoint_marker(work_dir)

    rep = [
        f"# Presentation Audit Report — `{payload.get('case_id')}`",
        f"- **Status**: `{final_status}` | **Main/Backup Slides**: `{len(main_slides)}/{len(backup_slides)}` | **Duration**: `{total_dur}` min (target `{target_dur}`)",
        f"- **PPTX OOXML**: `{pptx_info.get('valid_ooxml')}` | **Rendered Previews**: `{len(rendered_previews)}` | **Grounding**: `{g_rate:.1%}` | **Q&A**: `{len(qa_items)}`",
    ]
    if answer_text:
        rep.append("\n## Storyline & Adaptation Summary\n\n" + answer_text)
    if warnings:
        rep.append("\n## Audit Warnings")
        for wm in warnings:
            rep.append(f"- {wm}")
    write_text_lf(output_dir / "deck-audit-report.md", "\n".join(rep))

    c_val = validate_harness_contract(res_path, case_path=case_path, work_dir=work_dir, harness_contract=True)
    if not c_val["valid"]:
        errors.extend(c_val["errors"])
    if args.strict and warnings:
        errors.extend([f"[strict] {w}" for w in warnings])

    val_obj = {"valid": not errors, "status": final_status, "scorecard": scorecard, "contract_check": c_val, "warnings": warnings, "errors": errors, "artifacts": artifacts}
    write_json_lf(output_dir / "validation.json", val_obj)
    write_json_lf(work_dir / "build-report.json", val_obj)

    print(f"=== ACAD-PPT BUILD {'PASS' if not errors else 'FAIL'} | case_id={payload.get('case_id')} | status={final_status} ===")
    print(f"Slides={len(main_slides)}+{len(backup_slides)}bkp | Dur={total_dur}/{target_dur}m | PPTX={pptx_info.get('valid_ooxml')} | Previews={len(rendered_previews)} | Ground={g_rate:.1%} | QA={len(qa_items)}")
    print(f"Warnings={len(warnings)} | Errors={len(errors)} | Dense={dense_slides} DupNotes={dup_notes_slides} MissNotes={missing_notes_slides}")
    for wm in warnings[:8]:
        print(f"  [WARN] {wm}")
    for em in errors[:8]:
        print(f"  [ERR]  {em}")
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deterministic engine for Evidence-Based Academic Presentations.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Inspect source papers, figures, PPTX templates/starting decks, and write early checkpoint.")
    pi.add_argument("--case", default=None, help="Path to case.json")
    pi.add_argument("--input", required=True, help="Path to input directory")
    pi.add_argument("--work", required=True, help="Path to scratch work directory")
    pi.add_argument("--output", required=True, help="Path to final output directory")

    pb = sub.add_parser("build", help="Generate/adapt editable PPTX, render PDF/PNG previews, run 8-point audit, and emit result.json.")
    pb.add_argument("--spec", required=True, help="Path to deck-spec.json")
    pb.add_argument("--answer-file", default=None, help="Optional Markdown narrative explaining storyline and trade-offs")
    pb.add_argument("--case", default=None, help="Path to case.json")
    pb.add_argument("--input", default=None, help="Path to input directory for resolving figure_refs")
    pb.add_argument("--index", default=None, help="Path to material-index.json")
    pb.add_argument("--work", required=True, help="Path to scratch work directory")
    pb.add_argument("--output", required=True, help="Path to final output directory")
    pb.add_argument("--no-render", action="store_true", help="Skip LibreOffice PDF/PNG slide preview conversion")
    pb.add_argument("--strict", action="store_true", help="Treat audit warnings as exit-code-1 errors")
    return p


def main() -> int:
    args = build_parser().parse_args()
    return cmd_init(args) if args.cmd == "init" else cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
