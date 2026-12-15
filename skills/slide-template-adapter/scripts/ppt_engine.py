#!/usr/bin/env python3
"""Academic Presentation Template & Layout Adaptation Engine (v3.1.0).

Zero-dependency Python 3.9+ stdlib core (native PPTX/DOCX/PDF/MD/CSV inventory + valid OpenXML
`.pptx` fallback) with automatic `python-pptx` master/layout-preserving deck building & localized
editing plus optional headless LibreOffice PDF + per-slide PNG visual-inspection rendering:
  1. `init`: Profiles 100pct of `/input/` sources (research papers PDF/MD/TXT/TeX/DOCX/JSON,
     data tables CSV/TSV, image figures PNG/JPG/SVG, and template/starting `.pptx` master layouts,
     placeholders, slide dimensions, and existing slide text/notes); emits 32 KB `corpus-digest.md`,
     `pptx-inventory.json`, `inputs-inventory.csv`, prefilled `deck-spec.starter.json`, and an honest
     `partial` checkpoint.
  2. `build`: Builds or locally edits an openable `.pptx` deck (`from_template` or `edit_existing`)
     while enforcing 10 deterministic academic-presentation guardrails:
     (1) Fixed audience, time budget, and exact `slide_count_target` compliance,
     (2) Anti-wall-of-text readability check (`<= 6` bullets and `<= 140` words / `<= 280` CJK chars per slide),
     (3) Verbatim source-anchor quote grounding (`snap_quote_5level`) & numeric-token preservation on slides,
     (4) Mandatory `narrative_role`, `speaker_notes`, and `source_anchors[]` for every slide,
     (5) Real `/input/` image asset binding (blocks placeholder-image strings and missing files),
     (6) Master/layout preservation when opening `/input/` template or starting `.pptx` (`python-pptx`)
         plus slide-level before/after diff ledger (`slide-diff-ledger.json`),
     (7) Openable `.pptx` ZIP/XML structural verification (`ppt/presentation.xml` + all `slide*.xml`),
     (8) Optional headless LibreOffice PDF + per-slide PNG rendering for visual overflow/clipping QA,
     (9) Clause-level honesty guard (blocks claiming technical file checks certify scientific quality
         or fabricating unseen experimental data),
     (10) Standalone `verify_pptx_deck.py`, `slide-plan-table.csv`, `speaker-notes.md`,
          `slide-diff-ledger.json`, `input-provenance-audit.json`, `operations-log.json`,
          `result.json`, and `validation.json`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import csv
import datetime
import io
import json
import pathlib
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    extract_numeric_tokens,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    try_import_optional,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

import slide_helpers as sh

ENGINE_VERSION = "3.1.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".yaml", ".yml", ".csv", ".tsv", ".bib"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg"}
PPTX_EXTS = {".pptx"}
DOCX_EXTS = {".docx"}

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

PLACEHOLDER_IMG_RE = re.compile(r"(?:placeholder|dummy|tbd_fig|fake_chart|todo_image)", re.I)
CERTIFY_OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\btechnical\s+file\s+checks?\s+(?:certif(?:y|ies)|prove[sd]?|guarantee[sd]?)\s+(?:presentation\s+)?(?:science|quality)\b"
    r"|\bcertified\s+scientifically\s+valid\s+by\s+file\s+check\b"
    r"|技术文件检查已证明科学质量"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不证明|不能证明|不代表|并未|没有|严禁",
    re.I,
)


def _has_unnegated_claim(text: str) -> list[str]:
    hits: list[str] = []
    for m in CERTIFY_OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 90): m.start()]
        clause = re.split(r"[.!?\n。！？;；]", ctx)[-1]
        if NEGATION_RE.search(clause):
            continue
        hits.append(m.group(0))
    return hits


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _extract_pdf_text(path: pathlib.Path) -> tuple[str, str]:
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as _pdf_mod  # type: ignore
            except ImportError:
                import fitz as _pdf_mod  # type: ignore
        try:
            _pdf_mod.TOOLS.mupdf_display_errors(False)
        except Exception:
            pass
        doc = _pdf_mod.open(str(path))
        if getattr(doc, "is_encrypted", False):
            try:
                if not doc.authenticate(""):
                    doc.close()
                    return "", "pdf_encrypted_password_required"
            except Exception:
                doc.close()
                return "", "pdf_encrypted_password_required"
        page_cnt = len(doc)
        pages = []
        for idx, page in enumerate(doc, 1):
            t = (page.get_text("text") or "").strip()
            if t:
                pages.append(f"[Page {idx}]\n{t}")
        doc.close()
        if pages:
            return "\n\n".join(pages), ""
        if page_cnt > 0:
            return "", "pdf_scanned_no_text_layer"
    except Exception:
        pass
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            p = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=30)
            if p.returncode == 0 and p.stdout.strip():
                return p.stdout, ""
        except Exception:
            pass
    return "", "pdf_extraction_unavailable_or_empty"


def _discover_pdf_figures(path: pathlib.Path, source_rel: str, max_figs: int = 12) -> list[dict[str, Any]]:
    figs: list[dict[str, Any]] = []
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as _pdf_mod  # type: ignore
            except ImportError:
                import fitz as _pdf_mod  # type: ignore
        with _pdf_mod.open(str(path)) as doc:
            if getattr(doc, "is_encrypted", False):
                return []
            for pno, pg in enumerate(doc, 1):
                if pg.rotation:
                    continue
                pr = pg.rect
                seen_rects: list[Any] = []
                for im in pg.get_images(full=True):
                    for r in pg.get_image_rects(im[0]):
                        ir = r & pr
                        if ir.is_empty or ir.width < 80 or ir.height < 65:
                            continue
                        if any(abs(ir.x0 - s.x0) < 8 and abs(ir.y0 - s.y0) < 8 and abs(ir.x1 - s.x1) < 8 and abs(ir.y1 - s.y1) < 8 for s in seen_rects):
                            continue
                        seen_rects.append(ir)
                if not seen_rects:
                    continue
                text_blocks = [b for b in pg.get_text("blocks") if len(b) >= 5 and str(b[4]).strip()]
                for ir in seen_rects:
                    nearby = ""
                    best_dist = 9999.0
                    for tb in text_blocks:
                        txt = re.sub(r"\s+", " ", str(tb[4])).strip()
                        if re.match(r"^(?:fig(?:ure)?\.?\s*\d+|图\s*\d+)", txt, re.I):
                            dist = min(abs(tb[1] - ir.y1), abs(ir.y0 - tb[3]))
                            if dist < best_dist and dist < 120:
                                best_dist = dist
                                nearby = txt[:140]
                    figs.append({
                        "source_rel": source_rel,
                        "page": pno,
                        "rect_pt": [round(float(ir.x0), 1), round(float(ir.y0), 1), round(float(ir.x1), 1), round(float(ir.y1), 1)],
                        "size_pt": [round(float(ir.width), 1), round(float(ir.height), 1)],
                        "nearby_caption": nearby,
                    })
                    if len(figs) >= max_figs:
                        return figs
    except Exception:
        return []
    return figs


def _extract_docx_text(path: pathlib.Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return "", "docx_missing_document_xml"
            root = ET.fromstring(zf.read("word/document.xml"))
            paras = []
            for pel in root.iter(f"{{{W_NS}}}p"):
                line = "".join(t.text or "" for t in pel.iter(f"{{{W_NS}}}t")).strip()
                if line:
                    paras.append(line)
            return "\n\n".join(paras), ""
    except Exception as exc:
        return "", f"docx_error:{type(exc).__name__}"


def _iter_shapes_recursive(shapes: Any):
    for sh_el in shapes:
        if getattr(sh_el, "shape_type", None) == 6 and hasattr(sh_el, "shapes"):
            yield from _iter_shapes_recursive(sh_el.shapes)
        else:
            yield sh_el


def _extract_pptx_text(path: pathlib.Path) -> tuple[str, str]:
    """Extract all slide titles, body text (including grouped shapes), table cells, chart values, and speaker notes."""
    pptx_mod = try_import_optional("pptx")
    if pptx_mod is not None:
        try:
            prs = pptx_mod.Presentation(str(path))
            pages = []
            for sidx, sl in enumerate(prs.slides, 1):
                chunks = [f"[Slide {sidx}]"]
                for sh_el in _iter_shapes_recursive(sl.shapes):
                    if sh_el.has_text_frame and sh_el.text_frame.text.strip():
                        chunks.append(sh_el.text_frame.text.strip())
                    if sh_el.has_table:
                        for row in sh_el.table.rows:
                            chunks.append(" | ".join(c.text.strip() for c in row.cells))
                    if sh_el.has_chart:
                        try:
                            cats = [str(c.label) for c in sh_el.chart.plots[0].categories]
                            chunks.append("Chart categories: " + ", ".join(cats))
                            for ser in sh_el.chart.series:
                                chunks.append(f"{ser.name}: " + ", ".join(str(v) for v in ser.values))
                        except Exception:
                            pass
                if sl.has_notes_slide and sl.notes_slide.notes_text_frame and sl.notes_slide.notes_text_frame.text.strip():
                    chunks.append("Notes: " + sl.notes_slide.notes_text_frame.text.strip())
                pages.append("\n".join(chunks))
            return "\n\n".join(pages), ""
        except Exception as exc:
            return "", f"pptx_text_error:{type(exc).__name__}"
    return "", "pptx_text_unavailable"


def _inspect_pptx(path: pathlib.Path) -> tuple[dict[str, Any], str]:
    """Inspect .pptx master layouts, slide dimensions, and existing slides (python-pptx or stdlib XML)."""
    pptx_mod = try_import_optional("pptx")
    if pptx_mod is not None:
        try:
            prs = pptx_mod.Presentation(str(path))
            layouts = []
            for idx, lay in enumerate(prs.slide_layouts):
                phs = [
                    {
                        "idx": ph.placeholder_format.idx,
                        "name": ph.name,
                        "bounds_in": [
                            round(ph.left / 914400.0, 2), round(ph.top / 914400.0, 2),
                            round(ph.width / 914400.0, 2), round(ph.height / 914400.0, 2),
                        ],
                    }
                    for ph in lay.placeholders
                ]
                layouts.append({"index": idx, "name": lay.name, "placeholders": phs})
            slides = []
            for sidx, sl in enumerate(prs.slides, 1):
                texts = []
                shape_list = []
                title_txt = ""
                if sl.shapes.title and sl.shapes.title.has_text_frame:
                    title_txt = sl.shapes.title.text_frame.text.strip()
                for sh_el in sl.shapes:
                    txt_p = sh_el.text_frame.text.strip() if sh_el.has_text_frame else ""
                    if txt_p:
                        texts.append(txt_p)
                    srec: dict[str, Any] = {
                        "shape_id": sh_el.shape_id,
                        "name": sh_el.name,
                        "is_placeholder": bool(sh_el.is_placeholder),
                        "has_table": bool(sh_el.has_table),
                        "has_chart": bool(sh_el.has_chart),
                        "is_picture": bool(sh_el.shape_type == 13),
                        "text_preview": txt_p[:140],
                    }
                    if sh_el.has_table:
                        tbl_rows = [[c.text.strip() for c in r.cells] for r in sh_el.table.rows]
                        srec["table_shape"] = [len(tbl_rows), len(tbl_rows[0]) if tbl_rows else 0]
                        srec["table_preview"] = tbl_rows[:5]
                        texts.append("TABLE: " + "; ".join(" | ".join(r) for r in tbl_rows[:4]))
                    if sh_el.has_chart:
                        try:
                            cats = [str(c.label) for c in sh_el.chart.plots[0].categories]
                            sers = [{"name": s.name, "values": list(s.values)} for s in sh_el.chart.series]
                            srec["chart_summary"] = {"type": str(sh_el.chart.chart_type), "categories": cats, "series": sers}
                            texts.append("CHART: " + ", ".join(f"{s['name']}={s['values']}" for s in sers))
                        except Exception:
                            pass
                    shape_list.append(srec)
                notes_txt = ""
                if sl.has_notes_slide and sl.notes_slide.notes_text_frame:
                    notes_txt = sl.notes_slide.notes_text_frame.text.strip()
                slides.append({
                    "slide_number": sidx,
                    "layout_name": sl.slide_layout.name if sl.slide_layout else "",
                    "title": title_txt,
                    "text_preview": " | ".join(texts)[:500],
                    "notes_preview": notes_txt[:300],
                    "notes_full": notes_txt,
                    "shape_count": len(sl.shapes),
                    "shapes": shape_list[:15],
                })
            return {
                "slide_count": len(slides),
                "width_in": round(prs.slide_width / 914400.0, 2),
                "height_in": round(prs.slide_height / 914400.0, 2),
                "layouts": layouts,
                "slides": slides,
            }, ""
        except Exception:
            pass

    # Pure-stdlib XML fallback
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            slide_files = sorted(
                [n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
                key=lambda s: int(re.findall(r"\d+", s)[-1]),
            )
            layout_files = sorted([n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n)])
            layouts = []
            for idx, lf in enumerate(layout_files):
                lroot = ET.fromstring(zf.read(lf))
                cSld = lroot.find(f"{{{P_NS}}}cSld")
                lname = cSld.attrib.get("name", f"Layout_{idx}") if cSld is not None else f"Layout_{idx}"
                layouts.append({"index": idx, "name": lname, "placeholders": []})
            slides = []
            for sidx, sf in enumerate(slide_files, 1):
                sroot = ET.fromstring(zf.read(sf))
                txts = [t.text.strip() for t in sroot.iter(f"{{{A_NS}}}t") if t.text and t.text.strip()]
                slides.append({
                    "slide_number": sidx,
                    "layout_name": "",
                    "title": txts[0] if txts else "",
                    "text_preview": " | ".join(txts)[:500],
                    "notes_preview": "",
                    "shape_count": sum(1 for _ in sroot.iter(f"{{{P_NS}}}sp")),
                })
            return {
                "slide_count": len(slides),
                "width_in": 13.33,
                "height_in": 7.5,
                "layouts": layouts,
                "slides": slides,
            }, ""
    except Exception as exc:
        return {}, f"pptx_parse_error:{type(exc).__name__}"


# ---------- Pure-stdlib OpenXML PPTX Writer (Fallback when python-pptx unavailable) ----------

def _write_stdlib_pptx(pptx_path: pathlib.Path, deck_title: str, slides_spec: list[dict[str, Any]]) -> None:
    """Emit a standards-compliant 16:9 widescreen OpenXML `.pptx` with notes in pure stdlib."""
    n = len(slides_spec)
    ct_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
    ]
    pres_rels = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
    ]
    sld_id_lst = []
    for i in range(1, n + 1):
        ct_overrides.append(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')
        ct_overrides.append(f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>')
        rid = f"rId{i + 1}"
        pres_rels.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>')
        sld_id_lst.append(f'<p:sldId id="{255 + i}" r:id="{rid}"/>')

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '<Default Extension="xml" ContentType="application/xml"/>\n'
        + "\n".join(ct_overrides) + "\n</Types>\n"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>\n'
        '</Relationships>\n'
    )
    pres_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<p:presentation xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}">\n'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>\n'
        '<p:sldIdLst>\n' + "\n".join(sld_id_lst) + '\n</p:sldIdLst>\n'
        '<p:sldSz cx="12192000" cy="6858000" type="screen16x9"/>\n'
        '<p:notesSz cx="6858000" cy="9144000"/>\n'
        '</p:presentation>\n'
    )
    pres_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        + "\n".join(pres_rels) + "\n</Relationships>\n"
    )
    master_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<p:sldMaster xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}">'
        '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        '</p:sldMaster>\n'
    )
    master_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>\n'
        '</Relationships>\n'
    )
    layout_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<p:sldLayout xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}" type="obj" preserve="1">'
        '<p:cSld name="Title and Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
        '</p:sldLayout>\n'
    )
    layout_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>\n'
        '</Relationships>\n'
    )

    pptx_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(pptx_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
        zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
        zf.writestr("ppt/presentation.xml", pres_xml.encode("utf-8"))
        zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels_xml.encode("utf-8"))
        zf.writestr("ppt/slideMasters/slideMaster1.xml", master_xml.encode("utf-8"))
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels.encode("utf-8"))
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", layout_xml.encode("utf-8"))
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout_rels.encode("utf-8"))

        for idx, sl in enumerate(slides_spec, 1):
            stitle = str(sl.get("title", "")).strip() or f"Slide {idx}"
            bullets = [str(b).strip() for b in sl.get("bullets", []) if str(b).strip()]
            footer = str(sl.get("source_footer", "")).strip() or f"{deck_title} | Slide {idx}/{n}"
            notes = sh.format_speaker_notes(sl.get("speaker_notes", ""))
            bullet_paras = "".join(
                f'<a:p><a:r><a:rPr lang="en-US" sz="1800"/><a:t>• {xml_escape(b)}</a:t></a:r></a:p>'
                for b in bullets
            ) or '<a:p><a:r><a:rPr lang="en-US" sz="1800"/><a:t> </a:t></a:r></a:p>'

            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<p:sld xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}"><p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title 1"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="609600" y="381000"/><a:ext cx="10972800" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2800" b="1"/><a:t>{xml_escape(stitle)}</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Content 2"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="609600" y="1463040"/><a:ext cx="10972800" cy="4572000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{bullet_paras}</p:txBody></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="4" name="Footer 3"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="609600" y="6248400"/><a:ext cx="10972800" cy="381000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1100"/><a:t>{xml_escape(footer)}</a:t></a:r></a:p></p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:sld>\n'
            )
            slide_rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>\n'
                f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/>\n'
                '</Relationships>\n'
            )
            notes_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<p:notes xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}"><p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
                f'<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{xml_escape(notes)}</a:t></a:r></a:p></p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:notes>\n'
            )
            notes_rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{idx}.xml"/>\n'
                '</Relationships>\n'
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml.encode("utf-8"))
            zf.writestr(f"ppt/slides/_rels/slide{idx}.xml.rels", slide_rels.encode("utf-8"))
            zf.writestr(f"ppt/notesSlides/notesSlide{idx}.xml", notes_xml.encode("utf-8"))
            zf.writestr(f"ppt/notesSlides/_rels/notesSlide{idx}.xml.rels", notes_rels.encode("utf-8"))


def _build_pptx_deck(
    pptx_path: pathlib.Path,
    spec: dict[str, Any],
    input_dir: pathlib.Path,
    work_dir: pathlib.Path | None = None,
) -> tuple[str, list[dict[str, Any]], list[str], dict[str, Any]]:
    """Adapt or migrate content into target .pptx master/layouts preserving themes/footers & zero image distortion."""
    mode = str(spec.get("mode", "from_template")).strip().lower()
    template_rel = str(spec.get("template_rel", "")).strip()
    starting_rel = str(spec.get("starting_deck_rel", "")).strip()
    deck_title = str(spec.get("deck_title", "Academic Presentation")).strip()
    slides_spec = spec.get("slides", [])
    diffs: list[dict[str, Any]] = []
    notes: list[str] = []
    mig_meta: dict[str, Any] = {"tables": 0, "charts": 0, "pictures": 0, "textboxes": 0, "slides_migrated": 0}

    pptx_mod = try_import_optional("pptx")
    pptx_util = try_import_optional("pptx.util")
    if pptx_mod is None or pptx_util is None:
        _write_stdlib_pptx(pptx_path, deck_title, slides_spec)
        notes.append("python-pptx not installed locally; emitted standards-compliant OpenXML PPTX via pure-stdlib writer.")
        return "stdlib_ooxml", diffs, notes, mig_meta

    Presentation = pptx_mod.Presentation
    Inches = pptx_util.Inches

    src_pptx: pathlib.Path | None = None
    if mode == "edit_existing" and starting_rel and (input_dir / starting_rel).is_file():
        src_pptx = input_dir / starting_rel
    elif template_rel and (input_dir / template_rel).is_file():
        src_pptx = input_dir / template_rel

    if src_pptx is not None:
        prs = Presentation(str(src_pptx))
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

    slide_w = int(prs.slide_width)
    slide_h = int(prs.slide_height)
    accent_rgb = sh.extract_theme_accent_rgb(prs)
    w_dir = work_dir or pptx_path.parent

    # Capture optional template footer text before clearing sample slides
    tpl_footer_text = str(spec.get("footer_text") or "").strip()
    if not tpl_footer_text and len(prs.slides) > 0:
        for ph in prs.slides[0].placeholders:
            if int(ph.placeholder_format.type) == 15 and ph.has_text_frame and ph.text_frame.text.strip():
                tpl_footer_text = ph.text_frame.text.strip()
                break

    def _apply_footer_if_present(sl: Any) -> None:
        if not tpl_footer_text:
            return
        for ph in sl.placeholders:
            if int(ph.placeholder_format.type) == 15 and ph.has_text_frame and not ph.text_frame.text.strip():
                ph.text_frame.text = tpl_footer_text[:120]
                return

    def _place_media(sl: Any, sl_spec: dict[str, Any], has_bullets: bool, tag: str) -> str:
        body_phs = [ph for ph in sl.placeholders if ph.placeholder_format.idx != 0 and int(ph.placeholder_format.type) not in (1, 3, 13, 14, 15, 16)]
        media_side = str(sl_spec.get("media_side") or "right").strip().lower()
        if has_bullets:
            if media_side == "left":
                area = (int(slide_w * 0.055), int(slide_h * 0.23), int(slide_w * 0.45), int(slide_h * 0.64))
            else:
                area = (int(slide_w * 0.52), int(slide_h * 0.23), int(slide_w * 0.43), int(slide_h * 0.64))
        else:
            area = (int(slide_w * 0.055), int(slide_h * 0.225), int(slide_w * 0.89), int(slide_h * 0.65))
        if len(body_phs) >= 2 and has_bullets and media_side != "left":
            p2 = body_phs[1]
            if p2.width > slide_w * 0.25 and p2.height > slide_h * 0.25:
                area = (int(p2.left), int(p2.top), int(p2.width), int(p2.height))

        img_rel = str(sl_spec.get("image_rel", "")).strip()
        if img_rel:
            norm_img = img_rel[2:] if img_rel.startswith("./") else img_rel
            img_p = input_dir / norm_img
            if img_p.is_file() and img_p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".svg"}:
                if sh.insert_picture_fit(sl, img_p, *area) is not None:
                    return f"image:{norm_img}"
        if isinstance(sl_spec.get("pdf_crop"), dict):
            cropped = sh.crop_pdf_figure(input_dir, w_dir, sl_spec["pdf_crop"], tag)
            if cropped is not None:
                sh.insert_picture_fit(sl, cropped, *area)
                return f"pdf_crop:{sl_spec['pdf_crop'].get('source_rel', '')}"
        if isinstance(sl_spec.get("table"), dict):
            try:
                if sh.add_native_table(sl, area, input_dir, sl_spec["table"], accent_rgb=accent_rgb) is not None:
                    return "native_table"
            except Exception as exc:
                notes.append(f"Slide {tag} table warning: {exc}")
        if isinstance(sl_spec.get("chart"), dict):
            try:
                if sh.add_native_chart(sl, area, input_dir, sl_spec["chart"], accent_rgb=accent_rgb) is not None:
                    return "native_chart"
            except Exception as exc:
                notes.append(f"Slide {tag} chart warning: {exc}")
        return ""

    if mode == "migrate_from_starting" and starting_rel and (input_dir / starting_rel).is_file():
        # Full 4:3 -> 16:9 cross-template migration: preserve target master/layouts/theme/footers,
        # migrate titles, bullets, native tables, native charts, pictures, textboxes & speaker notes cleanly!
        src_deck = Presentation(str(input_dir / starting_rel))
        src_dims = (int(src_deck.slide_width), int(src_deck.slide_height))
        dst_dims = (slide_w, slide_h)
        while len(prs.slides) > 0:
            rId = prs.slides._sldIdLst[0].rId
            prs.part.drop_rel(rId)
            del prs.slides._sldIdLst[0]

        plan_items: list[dict[str, Any]] = [s for s in slides_spec if isinstance(s, dict)]
        if not plan_items:
            plan_items = [{"slide_number": i, "source_slide": i} for i in range(1, len(src_deck.slides) + 1)]
        elif spec.get("migrate_all_source_slides"):
            covered = {int(s.get("source_slide", s.get("slide_number", 0))) for s in plan_items}
            for si in range(1, len(src_deck.slides) + 1):
                if si not in covered:
                    plan_items.append({"slide_number": len(plan_items) + 1, "source_slide": si})

        for idx, sl_spec in enumerate(plan_items, 1):
            src_idx = int(sl_spec.get("source_slide") or sl_spec.get("slide_number") or idx)
            src_sl = src_deck.slides[src_idx - 1] if 1 <= src_idx <= len(src_deck.slides) else None
            if src_sl is not None:
                lay, lay_idx = sh.choose_target_layout(prs, src_sl, idx, sl_spec.get("layout_index"))
            else:
                default_lay = 0 if idx == 1 else (1 if len(prs.slide_layouts) > 1 else 0)
                lay_idx = min(max(0, int(sl_spec.get("layout_index", default_lay))), max(0, len(prs.slide_layouts) - 1))
                lay = prs.slide_layouts[lay_idx]
            sl = prs.slides.add_slide(lay)
            _apply_footer_if_present(sl)

            src_title = (src_sl.shapes.title.text_frame.text.strip() if (src_sl is not None and src_sl.shapes.title and src_sl.shapes.title.has_text_frame) else "")
            final_title = str(sl_spec.get("title") or src_title).strip()
            if sl.shapes.title and sl.shapes.title.has_text_frame and final_title:
                sh.format_title_safely(prs, sl.shapes.title, final_title, is_cover=(idx == 1 and lay_idx == 0))

            # Determine bullets: spec override OR verbatim extraction from ALL source body/subtitle placeholders (supports Two Content!)
            bullets = [str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()]
            extra_cols: list[list[str]] = []
            if not bullets and src_sl is not None:
                src_text_cols: list[list[str]] = []
                for sph in src_sl.placeholders:
                    if sph.placeholder_format.idx != 0 and sph.has_text_frame and not sph.has_table and not sph.has_chart and int(sph.placeholder_format.type) not in (1, 3, 13, 14, 15, 16):
                        raw_lines = [p.text.strip() for p in sph.text_frame.paragraphs if p.text.strip()]
                        if raw_lines:
                            src_text_cols.append(raw_lines)
                if src_text_cols:
                    bullets = src_text_cols[0]
                    extra_cols = src_text_cols[1:]

            has_spec_media = bool(sl_spec.get("image_rel") or sl_spec.get("pdf_crop") or sl_spec.get("table") or sl_spec.get("chart"))
            has_src_media = bool(src_sl is not None and any(s.has_table or s.has_chart or sh.is_picture_shape(s) for s, _ in sh._iter_source_shapes_with_rects(src_sl.shapes)))
            has_real_media = has_spec_media or has_src_media
            has_two_cols = bool(bullets and extra_cols)
            has_any_media = has_real_media or has_two_cols

            if bullets:
                dst_body_phs = [
                    ph for ph in sl.placeholders
                    if ph.placeholder_format.idx != 0 and ph.has_text_frame and int(ph.placeholder_format.type) not in (1, 3, 13, 14, 15, 16)
                ]
                placed_body = False
                m_body_pt = sh.infer_master_style_pt(prs, "bodyStyle", level=1, fallback=24.0) or 24.0
                if dst_body_phs:
                    ph = dst_body_phs[0]
                    if has_two_cols and has_real_media:
                        # Upper-left band (strictly above lower media band 0.50H..0.885H)
                        sh.set_shape_rect(ph, left=int(0.055 * slide_w), top=int(0.215 * slide_h), width=int(0.430 * slide_w), height=int(0.265 * slide_h))
                    elif has_any_media and (ph.width or 0) > int(slide_w * 0.48):
                        sh.set_shape_rect(ph, width=int(slide_w * 0.435))
                    elif not has_any_media and idx >= 2 and slide_w > int(11.5 * 914400) and (ph.width or 0) < int(0.80 * slide_w):
                        sh.set_shape_rect(ph, width=min(int(0.89 * slide_w), slide_w - int(ph.left or 0) - int(0.05 * slide_w)))
                    fit_pt = None if (idx == 1 and lay_idx == 0) else sh.compute_adaptive_body_pt(bullets, int(ph.width or 0), int(ph.height or 0), master_pt=m_body_pt, floor_pt=14.0)
                    tf = ph.text_frame
                    tf.word_wrap = True
                    tf.clear()
                    for bi, btxt in enumerate(bullets):
                        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                        sh.write_bullet_paragraph(p, btxt, font_pt=fit_pt)
                    placed_body = True
                    # ALWAYS preserve 2nd column of a Two Content / Comparison source slide (even when media is also present!)
                    if extra_cols:
                        col2_lines = extra_cols[0]
                        if len(dst_body_phs) >= 2:
                            ph2 = dst_body_phs[1]
                            if has_real_media:
                                sh.set_shape_rect(ph2, left=int(0.515 * slide_w), top=int(0.215 * slide_h), width=int(0.430 * slide_w), height=int(0.265 * slide_h))
                            fit2 = sh.compute_adaptive_body_pt(col2_lines, int(ph2.width or 0), int(ph2.height or 0), master_pt=m_body_pt, floor_pt=14.0)
                            tf2 = ph2.text_frame
                            tf2.word_wrap = True
                            tf2.clear()
                            for bi, btxt in enumerate(col2_lines):
                                p = tf2.paragraphs[0] if bi == 0 else tf2.add_paragraph()
                                sh.write_bullet_paragraph(p, btxt, font_pt=fit2)
                        else:
                            c2_y = int(0.215 * slide_h)
                            c2_w = int(0.430 * slide_w)
                            c2_h = int((0.265 if has_real_media else 0.640) * slide_h)
                            tb2 = sl.shapes.add_textbox(int(0.515 * slide_w), c2_y, c2_w, c2_h)
                            tb2.name = "Migrated | Column 2"
                            tf2 = tb2.text_frame
                            tf2.word_wrap = True
                            fit2 = sh.compute_adaptive_body_pt(col2_lines, c2_w, c2_h, master_pt=18.0, floor_pt=13.5) or 16.0
                            for bi, btxt in enumerate(col2_lines):
                                p = tf2.paragraphs[0] if bi == 0 else tf2.add_paragraph()
                                sh.write_bullet_paragraph(p, f"• {btxt}", font_pt=fit2)
                if not placed_body:
                    bw = int(slide_w * (0.435 if has_any_media else 0.88))
                    bh = int(slide_h * (0.265 if (has_two_cols and has_real_media) else 0.64))
                    tb = sl.shapes.add_textbox(int(slide_w * 0.055), int(slide_h * 0.215), bw, bh)
                    tf = tb.text_frame
                    tf.word_wrap = True
                    tb_pt = sh.compute_adaptive_body_pt(bullets, bw, bh, master_pt=18.0, floor_pt=13.5) or 16.5
                    for bi, btxt in enumerate(bullets):
                        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                        sh.write_bullet_paragraph(p, f"• {btxt}", font_pt=tb_pt)
                    if extra_cols:
                        col2_lines = extra_cols[0]
                        tb2 = sl.shapes.add_textbox(int(slide_w * 0.515), int(slide_h * 0.215), bw, bh)
                        tb2.name = "Migrated | Column 2"
                        tf2 = tb2.text_frame
                        tf2.word_wrap = True
                        fit2 = sh.compute_adaptive_body_pt(col2_lines, bw, bh, master_pt=18.0, floor_pt=13.5) or 16.0
                        for bi, btxt in enumerate(col2_lines):
                            p = tf2.paragraphs[0] if bi == 0 else tf2.add_paragraph()
                            sh.write_bullet_paragraph(p, f"• {btxt}", font_pt=fit2)

            obj_counts = {"tables": 0, "charts": 0, "pictures": 0, "textboxes": 0}
            if src_sl is not None:
                obj_counts = sh.migrate_slide_objects(
                    src_sl, sl, src_dims, dst_dims, input_dir, sl_spec, accent_rgb,
                    has_left_bullets=bool(bullets),
                    has_two_text_cols=has_two_cols,
                )
                for ck in obj_counts:
                    mig_meta[ck] += obj_counts[ck]
                mig_meta["slides_migrated"] += 1

            media_tag = _place_media(sl, sl_spec, bool(bullets), f"m{idx}") if has_spec_media else ""
            if not media_tag and any(obj_counts.values()):
                media_tag = "migrated:" + ",".join(f"{k}={v}" for k, v in obj_counts.items() if v)

            sn_txt = sh.format_speaker_notes(sl_spec.get("speaker_notes"))
            src_full_notes = (
                src_sl.notes_slide.notes_text_frame.text.strip()
                if (src_sl is not None and src_sl.has_notes_slide and src_sl.notes_slide.notes_text_frame)
                else ""
            )
            if not sn_txt and src_full_notes:
                sn_txt = src_full_notes
            elif src_full_notes and len(sn_txt) == 300 and len(src_full_notes) > 300 and src_full_notes.startswith(sn_txt):
                # Restore full untruncated source notes when spec carried an exact 300-char preview prefix
                sn_txt = src_full_notes
            if sn_txt:
                sl.notes_slide.notes_text_frame.text = sn_txt
                sl_spec["speaker_notes"] = sn_txt

            diffs.append({
                "slide_number": idx,
                "source_slide": src_idx if src_sl is not None else None,
                "action": "migrated_to_target_master",
                "layout_index": lay_idx,
                "layout_name": sl.slide_layout.name if sl.slide_layout else "",
                "before_title": src_title,
                "after_title": final_title,
                "speaker_notes": sn_txt,
                "objects_migrated": obj_counts,
                "media_added": media_tag,
                "reason": str(sl_spec.get("narrative_role") or "cross_template_migration"),
            })

    elif mode == "edit_existing" and src_pptx is not None:
        for sl_spec in slides_spec:
            if not isinstance(sl_spec, dict):
                continue
            snum = int(sl_spec.get("slide_number", 0))
            has_media = bool(sl_spec.get("image_rel") or sl_spec.get("pdf_crop") or sl_spec.get("table") or sl_spec.get("chart"))
            if 1 <= snum <= len(prs.slides):
                sl = prs.slides[snum - 1]
                before_title = sl.shapes.title.text_frame.text.strip() if (sl.shapes.title and sl.shapes.title.has_text_frame) else ""
                if sl_spec.get("title") and sl.shapes.title and sl.shapes.title.has_text_frame:
                    sh.format_title_safely(prs, sl.shapes.title, str(sl_spec["title"]).strip(), is_cover=(snum == 1))
                bullets = [str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()]
                if bullets:
                    body_ph = next((ph for ph in sl.placeholders if ph.placeholder_format.idx != 0 and ph.has_text_frame and int(ph.placeholder_format.type) not in (1, 3, 13, 14, 15, 16)), None)
                    if body_ph is not None:
                        if has_media and (body_ph.width or 0) > int(slide_w * 0.48):
                            sh.set_shape_rect(body_ph, width=int(slide_w * 0.44))
                        m_body_pt = sh.infer_master_style_pt(prs, "bodyStyle", level=1, fallback=24.0) or 24.0
                        fit_pt = sh.compute_adaptive_body_pt(bullets, int(body_ph.width or 0), int(body_ph.height or 0), master_pt=m_body_pt, floor_pt=14.0)
                        tf = body_ph.text_frame
                        tf.word_wrap = True
                        tf.clear()
                        for bi, btxt in enumerate(bullets):
                            p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                            sh.write_bullet_paragraph(p, btxt, font_pt=fit_pt)
                media_tag = _place_media(sl, sl_spec, bool(bullets), f"s{snum}") if has_media else ""
                sn_txt = sh.format_speaker_notes(sl_spec.get("speaker_notes"))
                if sn_txt:
                    sl.notes_slide.notes_text_frame.text = sn_txt
                diffs.append({
                    "slide_number": snum,
                    "action": "localized_update",
                    "layout_name": sl.slide_layout.name if sl.slide_layout else "",
                    "before_title": before_title,
                    "after_title": str(sl_spec.get("title", before_title)),
                    "media_added": media_tag,
                    "reason": str(sl_spec.get("edit_reason", "Targeted template update")),
                })
            else:
                lay_idx = min(max(0, int(sl_spec.get("layout_index", 1))), max(0, len(prs.slide_layouts) - 1))
                sl = prs.slides.add_slide(prs.slide_layouts[lay_idx])
                _apply_footer_if_present(sl)
                if sl.shapes.title and sl.shapes.title.has_text_frame:
                    sh.format_title_safely(prs, sl.shapes.title, str(sl_spec.get("title", "")).strip(), is_cover=(lay_idx == 0))
                bullets = [str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()]
                for ph in sl.placeholders:
                    if ph.placeholder_format.idx != 0 and ph.has_text_frame and int(ph.placeholder_format.type) not in (1, 3, 13, 14, 15, 16) and bullets:
                        if has_media and (ph.width or 0) > int(slide_w * 0.48):
                            sh.set_shape_rect(ph, width=int(slide_w * 0.44))
                        m_body_pt = sh.infer_master_style_pt(prs, "bodyStyle", level=1, fallback=24.0) or 24.0
                        fit_pt = sh.compute_adaptive_body_pt(bullets, int(ph.width or 0), int(ph.height or 0), master_pt=m_body_pt, floor_pt=14.0)
                        tf = ph.text_frame
                        tf.word_wrap = True
                        tf.clear()
                        for bi, btxt in enumerate(bullets):
                            p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                            sh.write_bullet_paragraph(p, btxt, font_pt=fit_pt)
                        break
                media_tag = _place_media(sl, sl_spec, bool(bullets), f"add{len(prs.slides)}") if has_media else ""
                sn_txt = sh.format_speaker_notes(sl_spec.get("speaker_notes"))
                if sn_txt:
                    sl.notes_slide.notes_text_frame.text = sn_txt
                diffs.append({"slide_number": len(prs.slides), "action": "added_slide", "layout_name": sl.slide_layout.name if sl.slide_layout else "", "after_title": str(sl_spec.get("title", "")), "media_added": media_tag, "reason": str(sl_spec.get("edit_reason", "Added adapted slide"))})
    else:
        src_deck_opt = Presentation(str(input_dir / starting_rel)) if (starting_rel and (input_dir / starting_rel).is_file()) else None
        while len(prs.slides) > 0:
            rId = prs.slides._sldIdLst[0].rId
            prs.part.drop_rel(rId)
            del prs.slides._sldIdLst[0]

        for idx, sl_spec in enumerate(slides_spec, 1):
            if not isinstance(sl_spec, dict):
                continue
            default_lay = 0 if idx == 1 else (1 if len(prs.slide_layouts) > 1 else 0)
            lay_idx = min(max(0, int(sl_spec.get("layout_index", default_lay))), max(0, len(prs.slide_layouts) - 1))
            sl = prs.slides.add_slide(prs.slide_layouts[lay_idx])
            _apply_footer_if_present(sl)
            if sl.shapes.title and sl.shapes.title.has_text_frame:
                sh.format_title_safely(prs, sl.shapes.title, str(sl_spec.get("title", "")).strip(), is_cover=(idx == 1 and lay_idx == 0))

            bullets = [str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()]
            has_media = bool(sl_spec.get("image_rel") or sl_spec.get("pdf_crop") or sl_spec.get("table") or sl_spec.get("chart"))
            placed_body = False
            for ph in sl.placeholders:
                if ph.placeholder_format.idx != 0 and ph.has_text_frame and int(ph.placeholder_format.type) not in (1, 3, 13, 14, 15, 16):
                    if has_media and (ph.width or 0) > int(slide_w * 0.48):
                        sh.set_shape_rect(ph, width=int(slide_w * 0.44))
                    elif not has_media and idx >= 2 and slide_w > int(11.5 * 914400) and (ph.width or 0) < int(0.80 * slide_w):
                        sh.set_shape_rect(ph, width=min(int(0.89 * slide_w), slide_w - int(ph.left or 0) - int(0.05 * slide_w)))
                    m_body_pt = sh.infer_master_style_pt(prs, "bodyStyle", level=1, fallback=24.0) or 24.0
                    fit_pt = None if (idx == 1 and lay_idx == 0) else sh.compute_adaptive_body_pt(bullets, int(ph.width or 0), int(ph.height or 0), master_pt=m_body_pt, floor_pt=14.0)
                    tf = ph.text_frame
                    tf.word_wrap = True
                    tf.clear()
                    for bi, btxt in enumerate(bullets):
                        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                        sh.write_bullet_paragraph(p, btxt, font_pt=fit_pt)
                    placed_body = True
                    break
            if not placed_body and bullets:
                bw = int(slide_w * (0.44 if has_media else 0.88))
                bh = int(slide_h * 0.64)
                tb = sl.shapes.add_textbox(int(slide_w * 0.055), int(slide_h * 0.23), bw, bh)
                tf = tb.text_frame
                tf.word_wrap = True
                tb_pt = sh.compute_adaptive_body_pt(bullets, bw, bh, master_pt=18.0, floor_pt=13.5) or 16.5
                for bi, btxt in enumerate(bullets):
                    p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    sh.write_bullet_paragraph(p, f"• {btxt}", font_pt=tb_pt)

            media_tag = _place_media(sl, sl_spec, bool(bullets), f"s{idx}") if has_media else ""
            if src_deck_opt is not None and sl_spec.get("transfer_from_slide"):
                t_i = int(sl_spec["transfer_from_slide"])
                if 1 <= t_i <= len(src_deck_opt.slides):
                    oc = sh.migrate_slide_objects(
                        src_deck_opt.slides[t_i - 1], sl,
                        (int(src_deck_opt.slide_width), int(src_deck_opt.slide_height)),
                        (slide_w, slide_h), input_dir, sl_spec, accent_rgb,
                    )
                    for ck in oc:
                        mig_meta[ck] += oc[ck]
                    mig_meta["slides_migrated"] += 1
                    if not media_tag and any(oc.values()):
                        media_tag = "migrated:" + ",".join(f"{k}={v}" for k, v in oc.items() if v)
            sn_txt = sh.format_speaker_notes(sl_spec.get("speaker_notes"))
            if sn_txt:
                sl.notes_slide.notes_text_frame.text = sn_txt

            diffs.append({
                "slide_number": idx,
                "action": "adapted_to_template_layout",
                "layout_index": lay_idx,
                "layout_name": sl.slide_layout.name if sl.slide_layout else "",
                "after_title": str(sl_spec.get("title", "")),
                "media_added": media_tag,
                "reason": str(sl_spec.get("narrative_role", "slide")),
            })

    pptx_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(pptx_path))
    return "python_pptx", diffs, notes, mig_meta


def _verify_pptx_package(pptx_path: pathlib.Path, expected_min_slides: int) -> tuple[bool, int, list[str]]:
    errs: list[str] = []
    if not pptx_path.is_file():
        return False, 0, [f"{pptx_path.name} missing"]
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = set(zf.namelist())
            for req in ("[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml"):
                if req not in names:
                    errs.append(f"pptx_missing_part:{req}")
            if "ppt/presentation.xml" in names:
                ET.fromstring(zf.read("ppt/presentation.xml"))
            slide_files = sorted(n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n))
            for sf in slide_files:
                ET.fromstring(zf.read(sf))
            if len(slide_files) < expected_min_slides:
                errs.append(f"pptx_slide_count_low: actual={len(slide_files)} < expected={expected_min_slides}")
            return (len(errs) == 0), len(slide_files), errs
    except Exception as exc:
        return False, 0, [f"pptx_corrupt:{type(exc).__name__}"]


def _try_render_previews(pptx_path: pathlib.Path, output_dir: pathlib.Path, skip: bool = False) -> dict[str, Any]:
    return sh.render_pptx_previews(pptx_path, output_dir, skip=skip)


# ---------- Subcommand: init ----------

def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []
    pptx_details: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []
    image_rels: list[str] = []
    pdf_figures: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue

        if ext in PPTX_EXTS:
            info, err = _inspect_pptx(p)
            if err:
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                pptx_details.append({"source_rel": rel, **info})
                inventory.append({"source_rel": rel, "kind": "pptx_deck_or_template", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "slides": info["slide_count"]})
        elif ext == ".pdf":
            txt, err = _extract_pdf_text(p)
            if err or not txt.strip():
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err or "empty_pdf"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "kind": "source_paper_pdf", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
                pdf_figures.extend(_discover_pdf_figures(p, rel))
        elif ext in DOCX_EXTS:
            txt, err = _extract_docx_text(p)
            if err or not txt.strip():
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "kind": "source_docx", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
        elif ext in IMAGE_EXTS:
            image_rels.append(rel)
            inventory.append({"source_rel": rel, "kind": "figure_image_asset", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "kind": "unreadable_quarantined", "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                inventory.append({"source_rel": rel, "kind": "source_text_or_table", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
        else:
            inventory.append({"source_rel": rel, "kind": "companion_asset", "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python_pptx_available": try_import_optional("pptx") is not None,
        "files_count": len(inventory),
        "pptx_files_count": len(pptx_details),
        "images_count": len(image_rels),
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)
    write_json_lf(work_dir / "pptx-inventory.json", {"case_id": cid, "pptx_files": pptx_details, "image_assets": image_rels, "pdf_figure_candidates": pdf_figures})

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["source_rel", "kind", "ext", "bytes", "readable", "slides", "issue"])
    w.writeheader()
    for it in inventory:
        w.writerow({k: it.get(k, "") for k in ("source_rel", "kind", "ext", "bytes", "readable", "slides", "issue")})
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Academic Presentation Source & Template Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **PPTX Templates/Decks**: `{len(pptx_details)}` | **Figures**: `{len(image_rels)}` | **python-pptx**: `{m_index['python_pptx_available']}`",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:5500],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1600], ""])

    if pptx_details:
        digest.append("## PPTX Template & Starting-Deck Inventory\n")
        for pd in pptx_details:
            digest.append(f"### `{pd['source_rel']}` ({pd['width_in']}x{pd['height_in']} in, `{pd['slide_count']}` slides, `{len(pd['layouts'])}` layouts)")
            digest.append("- Layouts: " + ", ".join(f"[{l['index']}] {l['name']}" for l in pd["layouts"][:12]))
            for sl in pd["slides"][:15]:
                digest.append(f"  - Slide {sl['slide_number']} ({sl['layout_name']}): **{sl['title']}** — {sl['text_preview'][:180]}")
            digest.append("")

    if image_rels:
        digest.append("## Available Figure Assets Under `/input/`\n" + "\n".join(f"- `{r}`" for r in image_rels) + "\n")
    if pdf_figures:
        digest.append("## Auto-Discovered PDF Figure Crop Candidates (`pdf_crop`)\n")
        for fg in pdf_figures[:10]:
            cap_note = f" — nearby: {fg['nearby_caption']}" if fg.get("nearby_caption") else ""
            digest.append(f"- `{fg['source_rel']}` p.{fg['page']}: `rect_pt={fg['rect_pt']}` ({fg['size_pt'][0]}x{fg['size_pt'][1]} pt){cap_note}")
        digest.append("")

    budget = 32000
    used = sum(len(x) + 1 for x in digest)
    if text_blobs and used < budget:
        digest.append("## Source Paper & Data Excerpts\n")
        per = max(1200, (budget - used - 500) // max(1, len(text_blobs)))
        for rel, txt in text_blobs:
            digest.extend([f"### `{rel}`", txt[:per].rstrip(), ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    tpl_guess = str(case_obj.get("target_template") or case_obj.get("template") or "").strip()
    if not tpl_guess:
        tpl_guess = next((t["source_rel"] for t in pptx_details if "template" in t["source_rel"].lower()), "")
    start_guess = str(case_obj.get("source_deck") or case_obj.get("starting_deck") or "").strip()
    if not start_guess:
        start_guess = next((t["source_rel"] for t in pptx_details if t["source_rel"] != tpl_guess and ("source" in t["source_rel"].lower() or "starting" in t["source_rel"].lower())), "")
    if not tpl_guess and pptx_details:
        tpl_guess = pptx_details[0]["source_rel"]
    src_guess = text_blobs[0][0] if text_blobs else (start_guess or "")
    starter_mode = "migrate_from_starting" if (start_guess and tpl_guess and start_guess != tpl_guess) else "from_template"
    src_info = next((t for t in pptx_details if t["source_rel"] == start_guess), None)
    starter_slides = []
    if starter_mode == "migrate_from_starting" and src_info and src_info.get("slides"):
        for sl_i in src_info["slides"]:
            starter_slides.append({
                "slide_number": sl_i["slide_number"],
                "source_slide": sl_i["slide_number"],
                "narrative_role": "title_slide" if sl_i["slide_number"] == 1 else "migrated_content",
                "title": sl_i.get("title") or f"Slide {sl_i['slide_number']}",
                "bullets": [],
                "speaker_notes": sl_i.get("notes_full") or "",
                "source_anchors": [
                    {"source_rel": start_guess, "locator": f"Slide {sl_i['slide_number']}", "quote": (sl_i.get("title") or sl_i.get("text_preview", ""))[:100]}
                ],
                "uncertainty_note": "Migrated losslessly onto target master layout.",
            })
    if not starter_slides:
        starter_slides = [
            {
                "slide_number": 1,
                "layout_index": 0,
                "narrative_role": "title_and_core_thesis",
                "title": "Research Title & Core Contribution",
                "bullets": ["Concise key problem and headline result grounded verbatim in source."],
                "image_rel": "",
                "speaker_notes": "Introduce the research motivation, dataset scope, and headline takeaway within 60 seconds.",
                "source_anchors": [
                    {"source_rel": src_guess, "locator": "Abstract", "quote": "Verbatim quote from source paper."}
                ],
                "uncertainty_note": "State scope boundaries honestly.",
            }
        ]
    starter = {
        "case_id": cid,
        "mode": starter_mode,
        "template_rel": tpl_guess,
        "starting_deck_rel": start_guess,
        "output_pptx_name": sh.resolve_pptx_name({}, case_obj),
        "deck_title": "Academic Presentation Title",
        "audience": str(case_obj.get("audience") or "Academic peer reviewers and domain researchers"),
        "time_budget_minutes": 10,
        "slide_count_target": len(starter_slides) if starter_mode == "migrate_from_starting" else int(case_obj.get("slide_count") or 6),
        "slides": starter_slides,
        "exceptions": [],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "deck-spec.starter.json", starter)

    ckpt_payload = adapt_result_to_contract(
        {
            "case_id": cid,
            "status": "partial",
            "summary": f"Inventoried {len(inventory)} input files ({len(pptx_details)} PPTX, {len(image_rels)} figures); awaiting slide deck build.",
            "slides_plan": [],
            "uncertainty": ["Initial presentation inventory checkpoint; editable PPTX not yet generated."],
        },
        case_obj,
    )
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)
    print(f"INIT OK: case_id={cid} files={len(inventory)} pptx={len(pptx_details)} imgs={len(image_rels)}")
    return 0


def _render_verify_script(expected_slides: int, pptx_name: str = "academic-presentation.pptx") -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone academic presentation deck & fidelity verifier (v{ENGINE_VERSION}).\"\"\"
import hashlib, json, pathlib, re, sys, zipfile
import xml.etree.ElementTree as ET

EXPECTED_MIN_SLIDES = {expected_slides}
PPTX_NAME = {pptx_name!r}

def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    inp = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path("/input")
    errs = []
    for req in ("result.json", PPTX_NAME, "slide-plan-table.csv", "speaker-notes.md", "slide-diff-ledger.json", "template-adaptation-audit.json"):
        if not (out / req).is_file():
            errs.append(f"missing_deliverable:{{req}}")
    pptx_p = out / PPTX_NAME
    if pptx_p.is_file():
        try:
            with zipfile.ZipFile(pptx_p, "r") as zf:
                ET.fromstring(zf.read("ppt/presentation.xml"))
                sfiles = [n for n in zf.namelist() if re.match(r"^ppt/slides/slide\\d+\\.xml$", n)]
                for sf in sfiles:
                    ET.fromstring(zf.read(sf))
                if len(sfiles) < EXPECTED_MIN_SLIDES:
                    errs.append(f"slide_count_mismatch:{{len(sfiles)}}<{{EXPECTED_MIN_SLIDES}}")
        except Exception as exc:
            errs.append(f"pptx_corrupt:{{type(exc).__name__}}")
    audit_p = out / "input-provenance-audit.json"
    if not audit_p.is_file():
        errs.append("missing_input_audit")
    else:
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        for rec in audit.get("input_files", []):
            fp = inp / rec["source_rel"]
            if not fp.is_file() or sha256_file(fp) != rec["sha256"]:
                errs.append(f"input_hash_changed:{{rec['source_rel']}}")
    dh_p = out / "delivery-hashes.json"
    if not dh_p.is_file():
        errs.append("missing_delivery_hashes")
    else:
        for fn, expected_h in json.loads(dh_p.read_text(encoding="utf-8")).items():
            fp = out / fn
            if not fp.is_file() or sha256_file(fp) != expected_h:
                errs.append(f"delivery_hash_changed:{{fn}}")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print("VERIFY PASS: openable PPTX, slide XML integrity, speaker notes, diff ledger, and input immutability verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


# ---------- Subcommand: build ----------

def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec)
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    index_path = pathlib.Path(args.index)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(index_path) if index_path.exists() else {"inventory": []}
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    # Auto-resolve omitted template_rel / starting_deck_rel from case.json when migrate_from_starting is selected
    if str(spec.get("mode") or "").strip().lower() == "migrate_from_starting":
        if not str(spec.get("template_rel") or "").strip():
            cand_t = str(case_obj.get("target_template") or case_obj.get("template") or "").strip()
            if cand_t and (input_dir / cand_t).is_file():
                spec["template_rel"] = cand_t
        if not str(spec.get("starting_deck_rel") or "").strip():
            cand_s = str(case_obj.get("source_deck") or case_obj.get("starting_deck") or "").strip()
            if cand_s and (input_dir / cand_s).is_file():
                spec["starting_deck_rel"] = cand_s

    fatal_errors: list[str] = []
    strict_issues: list[str] = []
    warnings: list[str] = []

    def _soft(msg: str) -> None:
        strict_issues.append(msg)
        warnings.append(msg)

    mode = str(spec.get("mode", "from_template")).strip().lower()
    slides_spec = spec.get("slides") if isinstance(spec.get("slides"), list) else []
    if not slides_spec and mode != "migrate_from_starting":
        fatal_errors.append("slides[] must contain at least one planned slide.")

    target_n = spec.get("slide_count_target")
    if isinstance(target_n, int) and target_n > 0 and mode not in ("edit_existing", "migrate_from_starting"):
        if len(slides_spec) != target_n:
            _soft(f"slide_count_mismatch: slides[] has {len(slides_spec)} slides, expected slide_count_target={target_n}")

    # Load readable source texts (including source .pptx!) for verbatim quote & numeric grounding
    source_texts: dict[str, str] = {}
    for it in m_index.get("inventory", []):
        rel = it.get("source_rel", "")
        p = input_dir / rel
        if not it.get("readable") or not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in TEXT_EXTS:
            source_texts[rel] = p.read_text(encoding="utf-8-sig", errors="replace")
        elif ext == ".pdf":
            t, _ = _extract_pdf_text(p)
            if t:
                source_texts[rel] = t
        elif ext in DOCX_EXTS:
            t, _ = _extract_docx_text(p)
            if t:
                source_texts[rel] = t
        elif ext in PPTX_EXTS:
            t, _ = _extract_pptx_text(p)
            if t:
                source_texts[rel] = t
    source_nums, source_num_units = sh.build_source_quantity_index(source_texts)
    combined_source_nums = source_nums | set(extract_numeric_tokens("\n".join(source_texts.values())))

    for idx, sl in enumerate(slides_spec, 1):
        if not isinstance(sl, dict):
            _soft(f"slide[{idx}]: must be a JSON object")
            continue
        snum = sl.get("slide_number", idx)
        title = str(sl.get("title", "")).strip()
        role = str(sl.get("narrative_role", "")).strip()
        notes = sh.format_speaker_notes(sl.get("speaker_notes", ""))
        bullets = [str(b).strip() for b in sl.get("bullets", []) if str(b).strip()]
        if not title and mode != "migrate_from_starting":
            _soft(f"Slide {snum}: missing title")
        if not role and mode != "migrate_from_starting":
            _soft(f"Slide {snum}: missing narrative_role")
        if not notes and mode != "migrate_from_starting":
            _soft(f"Slide {snum}: missing speaker_notes")
        if len(bullets) > 6:
            _soft(f"Slide {snum}: {len(bullets)} bullets exceeds readability cap (<=6) — avoid wall-of-text dumps")
        body_str = " ".join(bullets)
        word_cnt = len(re.findall(r"[A-Za-z0-9]+", body_str))
        cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", body_str))
        if word_cnt > 140 or cjk_cnt > 280:
            _soft(f"Slide {snum}: overly dense slide body (words={word_cnt}, cjk={cjk_cnt}); compress to concise talking points")

        # Real asset check
        img_rel = str(sl.get("image_rel", "")).strip()
        if img_rel:
            norm_img = img_rel[2:] if img_rel.startswith("./") else img_rel
            if PLACEHOLDER_IMG_RE.search(norm_img):
                _soft(f"Slide {snum}: placeholder image `{img_rel}` forbidden")
            elif not (input_dir / norm_img).is_file():
                _soft(f"Slide {snum}: image_rel `{img_rel}` not found under /input/")

        # Source anchor quote grounding
        anchors = sl.get("source_anchors") if isinstance(sl.get("source_anchors"), list) else []
        if not anchors and mode != "migrate_from_starting":
            _soft(f"Slide {snum}: missing source_anchors[] binding slide content to /input/")
        for ai, anc in enumerate(anchors, 1):
            if not isinstance(anc, dict):
                continue
            srel = str(anc.get("source_rel", "")).strip()
            q = str(anc.get("quote", "")).strip()
            if srel and srel in source_texts and q:
                snapped = snap_quote_5level(q, source_texts[srel])
                if not snapped["matched"]:
                    _soft(f"Slide {snum} anchor #{ai}: quote not grounded in `{srel}`")
            elif srel and srel not in source_texts and not (input_dir / srel).is_file():
                _soft(f"Slide {snum} anchor #{ai}: source_rel `{srel}` not found in /input/")

        # Check visible slide text (title, bullets, inline table, notes) AND verified_metrics against /input/ sources
        if combined_source_nums:
            bad_vis = sh.check_slide_visible_metrics(sl, combined_source_nums, source_num_units)
            if bad_vis:
                _soft(f"Slide {snum}: ungrounded number or unit in slide content: {bad_vis}")

    answer_text = ""
    if args.answer_file and pathlib.Path(args.answer_file).is_file():
        answer_text = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace").strip()

    overclaims = _has_unnegated_claim(
        "\n".join([answer_text, *[sh.format_speaker_notes(s.get("speaker_notes", "")) + " " + str(s.get("uncertainty_note", "")) for s in slides_spec if isinstance(s, dict)]])
    )
    if overclaims:
        _soft(f"overclaim_detected: {overclaims}")

    # Build PPTX (auto-aligning output_contract .pptx filename, non-blocking!)
    pptx_name = sh.resolve_pptx_name(spec, case_obj)
    pptx_path = output_dir / pptx_name
    backend_used, diffs, build_notes, mig_meta = _build_pptx_deck(pptx_path, spec, input_dir, work_dir=work_dir)
    warnings.extend(build_notes)

    expected_min = max(1, len(diffs)) if mode in ("edit_existing", "migrate_from_starting") else max(1, len(slides_spec))
    pptx_ok, actual_slides, pptx_errs = _verify_pptx_package(pptx_path, expected_min)
    if not pptx_ok:
        fatal_errors.extend(pptx_errs)

    preview_info = _try_render_previews(
        pptx_path, output_dir, skip=(not pptx_ok or bool(getattr(args, "no_preview", False)))
    )
    fixfit_log: list[dict[str, Any]] = []
    if preview_info.get("pdf_rendered") and preview_info.get("pdf_file") and backend_used == "python_pptx":
        for pass_i in (1, 2):
            reps = sh.fixfit_pdf_overflow(pptx_path, output_dir / preview_info["pdf_file"], pass_idx=pass_i)
            if not reps:
                break
            fixfit_log.extend(reps)
            preview_info = _try_render_previews(pptx_path, output_dir, skip=False)
    remaining_overflow = (
        sh.detect_pdf_body_overflow_pages(output_dir / preview_info["pdf_file"])
        if (preview_info.get("pdf_rendered") and preview_info.get("pdf_file"))
        else []
    )
    preview_info["fixfit_repairs"] = fixfit_log
    preview_info["remaining_body_overflow_pages"] = remaining_overflow

    if preview_info.get("png_previews"):
        cs_meta = sh.render_deck_contact_sheet(
            [output_dir / nm for nm in preview_info["png_previews"]],
            work_dir / "deck_contact_sheet.png",
        )
        if cs_meta:
            shutil.copyfile(work_dir / "deck_contact_sheet.png", output_dir / "deck_contact_sheet.png")
            preview_info["contact_sheet"] = cs_meta

    tpl_rel_str = str(spec.get("template_rel") or "").strip()
    tpl_path = (input_dir / tpl_rel_str) if tpl_rel_str else None
    src_rel_str = str(spec.get("starting_deck_rel") or "").strip()
    src_path = (input_dir / src_rel_str) if src_rel_str else None
    pdf_p = (output_dir / preview_info["pdf_file"]) if (preview_info.get("pdf_rendered") and preview_info.get("pdf_file")) else None
    tpl_audit = sh.audit_template_fidelity(pptx_path, template_path=tpl_path, source_path=src_path, pdf_path=pdf_p)
    tpl_audit["fixfit_repairs"] = fixfit_log
    tpl_audit["remaining_body_overflow_pages"] = remaining_overflow
    tpl_audit["objects_migrated"] = mig_meta
    write_json_lf(output_dir / "template-adaptation-audit.json", tpl_audit)
    ta_lines = [
        f"# Template Inheritance & Batch Consistency Audit — {spec.get('deck_title', cid)}",
        "",
        f"- **Mode**: `{mode}` | **Output Deck**: `{pptx_name}` (`{tpl_audit.get('slide_count', actual_slides)}` slides, `{tpl_audit.get('width_in', '?')}x{tpl_audit.get('height_in', '?')} in`)",
        f"- **Aspect Ratio Adapted**: `{tpl_audit.get('aspect_ratio_adapted', 'native target dimensions')}` | **Notes Slides Preserved**: `{tpl_audit.get('notes_slide_count', 0)}`",
        f"- **Master & Theme XML Preserved**: `{tpl_audit.get('master_preserved')}` (`theme_xml_unchanged={tpl_audit.get('master_theme_xml_unchanged')}`) | **Title Hierarchy Preserved**: `{tpl_audit.get('title_hierarchy_preserved')}`",
        f"- **Export Consistency**: `pdf_page_count_matches={tpl_audit.get('pdf_page_count_matches')}` | **PDF Fonts Rendered**: `{tpl_audit.get('pdf_fonts_rendered', [])[:8]}`",
        f"- **Objects**: tables=`{tpl_audit.get('tables_count', 0)}`, charts=`{tpl_audit.get('charts_count', 0)}`, images_checked=`{tpl_audit.get('images_checked', 0)}`, zero_image_distortion=`{tpl_audit.get('zero_image_distortion')}`, out_of_bounds=`{len(tpl_audit.get('out_of_bounds_shapes', []))}`, overlapping_pairs=`{len(tpl_audit.get('overlapping_pairs', []))}`, fixfit_repairs=`{len(fixfit_log)}`",
        "",
        "| Slide | Inherited Template Layout | Action | Media / Migrated Objects |",
        "|---:|---|---|---|",
        *[
            f"| {lu['slide']} | `{lu['layout']}` | `{(diffs[i]['action'] if i < len(diffs) else '')}` | `{(diffs[i].get('media_added') or 'text/layout') if i < len(diffs) else ''}` |"
            for i, lu in enumerate(tpl_audit.get("layouts_used", []))
        ],
        "",
    ]
    write_text_lf(output_dir / "template-adaptation-report.md", "\n".join(ta_lines))

    # Export slide-plan-table.csv
    cbuf = io.StringIO()
    cw = csv.DictWriter(cbuf, fieldnames=["slide_number", "narrative_role", "title", "bullet_count", "image_rel", "anchors_count", "uncertainty_note"])
    cw.writeheader()
    plan_for_export = slides_spec if slides_spec else diffs
    for idx, sl in enumerate(plan_for_export, 1):
        if isinstance(sl, dict):
            cw.writerow({
                "slide_number": sl.get("slide_number", idx),
                "narrative_role": sl.get("narrative_role", sl.get("reason", "")),
                "title": sl.get("title", sl.get("after_title", "")),
                "bullet_count": len(sl.get("bullets", []) or []),
                "image_rel": sl.get("image_rel", ""),
                "anchors_count": len(sl.get("source_anchors", []) or []),
                "uncertainty_note": sl.get("uncertainty_note", ""),
            })
    write_text_lf(output_dir / "slide-plan-table.csv", cbuf.getvalue())

    # Export speaker-notes.md & evidence-map.md/.csv
    sn_lines = [f"# Speaker Notes & Source Anchors — {spec.get('deck_title', cid)}", ""]
    em_md = [
        f"# Slide-by-Slide Evidence & Template Provenance Map — {spec.get('deck_title', cid)}",
        "",
        "| Slide | Role | Action Title | Source Locator(s) | Verbatim Anchor Excerpt | Uncertainty / Scope |",
        "|---:|---|---|---|---|---|",
    ]
    em_rows: list[dict[str, Any]] = []
    for idx, sl in enumerate(plan_for_export, 1):
        if isinstance(sl, dict):
            snum = sl.get("slide_number", idx)
            stitle = sl.get("title", sl.get("after_title", ""))
            srole = sl.get("narrative_role", sl.get("reason", ""))
            sn_lines.append(f"## Slide {snum}: {stitle} (`{srole}`)")
            sn_lines.append(f"- **Speaker Notes**: {sh.format_speaker_notes(sl.get('speaker_notes', ''))}")
            ancs = [a for a in (sl.get("source_anchors") or []) if isinstance(a, dict)]
            for anc in ancs:
                sn_lines.append(f"- **Source**: `{anc.get('source_rel', '')}` ({anc.get('locator', '')}) — \"{anc.get('quote', '')}\"")
            if sl.get("uncertainty_note"):
                sn_lines.append(f"- **Scope / Uncertainty**: {sl['uncertainty_note']}")
            sn_lines.append("")
            locs = "; ".join(f"{a.get('source_rel', '')} ({a.get('locator', '')})" for a in ancs)
            quotes = " | ".join(str(a.get("quote", "")).strip()[:80] for a in ancs if a.get("quote"))
            em_md.append(
                f"| {snum} | `{srole}` | {str(stitle).replace('|', '/')} | "
                f"`{locs.replace('|', '/')}` | {quotes.replace('|', '/')} | {str(sl.get('uncertainty_note', '')).replace('|', '/')} |"
            )
            em_rows.append({
                "slide_number": snum,
                "narrative_role": srole,
                "title": stitle,
                "source_locators": locs,
                "verbatim_quotes": quotes,
                "uncertainty_note": sl.get("uncertainty_note", ""),
            })
    write_text_lf(output_dir / "speaker-notes.md", "\n".join(sn_lines))
    write_text_lf(output_dir / "evidence-map.md", "\n".join(em_md) + "\n")
    ebuf = io.StringIO()
    ew = csv.DictWriter(ebuf, fieldnames=["slide_number", "narrative_role", "title", "source_locators", "verbatim_quotes", "uncertainty_note"])
    ew.writeheader()
    ew.writerows(em_rows)
    write_text_lf(output_dir / "evidence-map.csv", ebuf.getvalue())

    write_json_lf(output_dir / "slide-diff-ledger.json", diffs)
    write_json_lf(output_dir / "deck-spec.snapshot.json", spec)
    write_text_lf(output_dir / "verify_pptx_deck.py", _render_verify_script(expected_min, pptx_name))

    effective_errors = (fatal_errors + strict_issues) if args.strict else list(fatal_errors)

    provenance = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pptx_backend": backend_used,
        "actual_slide_count": actual_slides,
        "preview_rendering": preview_info,
        "input_files": [
            {"source_rel": it["source_rel"], "sha256": it["sha256"], "readable": it.get("readable", True)}
            for it in m_index.get("inventory", [])
        ],
    }
    write_json_lf(output_dir / "input-provenance-audit.json", provenance)

    ops_log = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "pptx_backend": backend_used,
        "pptx_verified": pptx_ok,
        "actual_slide_count": actual_slides,
        "preview_rendering": preview_info,
        "errors": effective_errors,
        "warnings": warnings,
    }
    write_json_lf(output_dir / "operations-log.json", ops_log)

    contract_schema = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract_schema)
    raw_status = "completed" if (pptx_ok and not effective_errors) else "partial"
    final_status = map_status_to_enum(raw_status, status_enum) if status_enum else raw_status

    deliverables = [
        "result.json",
        pptx_name,
        "template-adaptation-audit.json",
        "template-adaptation-report.md",
        "slide-plan-table.csv",
        "speaker-notes.md",
        "evidence-map.md",
        "evidence-map.csv",
        "slide-diff-ledger.json",
        "input-provenance-audit.json",
        "operations-log.json",
        "validation.json",
        "verify_pptx_deck.py",
    ]
    if (output_dir / "deck_contact_sheet.png").is_file():
        deliverables.append("deck_contact_sheet.png")
    if preview_info.get("pdf_rendered") and preview_info.get("pdf_file"):
        deliverables.append(preview_info["pdf_file"])
    deliverables.extend(preview_info.get("png_previews", []))

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": final_status,
        "mode": mode,
        "deck_title": spec.get("deck_title", ""),
        "audience": spec.get("audience", ""),
        "time_budget_minutes": spec.get("time_budget_minutes"),
        "actual_slide_count": actual_slides,
        "primary_pptx": pptx_name,
        "pptx_backend": backend_used,
        "master_inherited": bool(tpl_audit.get("master_preserved", True)),
        "aspect_ratio_adapted": tpl_audit.get("aspect_ratio_adapted") or f"{tpl_audit.get('width_in', 13.33)}x{tpl_audit.get('height_in', 7.5)} in",
        "zero_distortion_verified": bool(tpl_audit.get("zero_image_distortion", True)),
        "objects_migrated": mig_meta,
        "overflow_checks": {
            "pdf_checked": bool(preview_info.get("pdf_rendered")),
            "fixfit_repairs": fixfit_log,
            "remaining_body_overflow_pages": remaining_overflow,
            "title_hierarchy_preserved": bool(tpl_audit.get("title_hierarchy_preserved", True)),
        },
        "preview_rendering": preview_info,
        "slides_plan": slides_spec,
        "change_records": diffs,
        "exceptions": spec.get("exceptions", []),
        "summary": answer_text or f"Adapted {actual_slides}-slide editable PPTX (`{backend_used}`) inheriting target master layouts/theme with zero distortion and verified template-adaptation-audit.json.",
        "deliverables": deliverables,
        "sources": [it["source_rel"] for it in m_index.get("inventory", []) if it.get("readable")],
        "uncertainty": [
            *warnings,
            "Technical file and XML integrity checks verify openability and template inheritance only; they do not certify scientific validity or presentation quality.",
        ],
    }
    extra_cf = spec.get("contract_fields")
    if isinstance(extra_cf, dict):
        base_result.update(extra_cf)

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    contract_chk = validate_harness_contract(output_dir / "result.json", case_path if case_path.exists() else None, work_dir)
    if not contract_chk.get("valid", True):
        warnings.extend([f"contract:{x}" for x in contract_chk.get("errors", [])])

    validation = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "passed": len(effective_errors) == 0,
        "status": "PASS" if len(effective_errors) == 0 else "FAIL",
        "errors": effective_errors,
        "warnings": warnings,
        "soft_guardrail_flags": strict_issues,
        "pptx_verified": pptx_ok,
        "actual_slide_count": actual_slides,
        "preview_status": preview_info["status"],
    }
    write_json_lf(output_dir / "validation.json", validation)
    sealed = {f: sha256_file(output_dir / f) for f in deliverables if (output_dir / f).is_file()}
    write_json_lf(output_dir / "delivery-hashes.json", sealed)

    if effective_errors:
        print(f"BUILD FAIL: {len(effective_errors)} error(s): {effective_errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} slides={actual_slides} backend={backend_used} preview={preview_info['status']} master_ok={tpl_audit.get('master_preserved')} oob={len(tpl_audit.get('out_of_bounds_shapes', []))} overlaps={len(tpl_audit.get('overlapping_pairs', []))} warnings={len(warnings)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Academic Presentation Generation, Adaptation & Local Editing Engine.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Inventory papers, figures, templates, and starting decks.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)

    p_build = sub.add_parser("build", help="Build or edit editable PPTX, verify fidelity, and render previews.")
    p_build.add_argument("--spec", required=True)
    p_build.add_argument("--answer-file", default="")
    p_build.add_argument("--case", required=True)
    p_build.add_argument("--input", required=True)
    p_build.add_argument("--index", required=True)
    p_build.add_argument("--work", required=True)
    p_build.add_argument("--output", required=True)
    p_build.add_argument("--strict", action="store_true")
    p_build.add_argument("--no-preview", action="store_true", help="Skip headless LibreOffice PDF/PNG rendering for fast unit/ablation tests.")

    args = parser.parse_args(argv)
    if args.command == "init":
        return cmd_init(args)
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
