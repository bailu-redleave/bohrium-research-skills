#!/usr/bin/env python3
"""Build editable research slides and check citations, embedded tables, chart data and timing."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import contextlib
import csv
import datetime
import io
import json
import os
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
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    try_import_optional,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

import native_deck as native
import evidence

ENGINE_VERSION = "3.4.2"
DEFAULT_PPTX_NAME = "academic-presentation.pptx"


def _resolve_pptx_name(spec: dict[str, Any], case_obj: dict[str, Any]) -> str:
    explicit = str(spec.get("output_pptx_name") or "").strip()
    if explicit and "/" not in explicit and "\\" not in explicit and explicit.lower().endswith(".pptx"):
        return explicit
    contract = case_obj.get("output_contract", {}) if isinstance(case_obj, dict) else {}
    if isinstance(contract, dict):
        props = contract.get("properties") if isinstance(contract.get("properties"), dict) else contract
        for v in props.values():
            cand = ""
            if isinstance(v, dict):
                cand = str(v.get("value") or v.get("default") or v.get("path") or "").strip()
            elif isinstance(v, str):
                cand = v.strip()
            if cand.lower().endswith(".pptx"):
                bn = pathlib.Path(cand).name
                if bn and "backup" not in bn.lower():
                    return bn
        req_files = contract.get("required_files")
        if isinstance(req_files, list):
            for rf in req_files:
                s = str(rf or "").strip()
                if s.lower().endswith(".pptx") and "backup" not in s.lower():
                    bn = pathlib.Path(s).name
                    if bn:
                        return bn
    return DEFAULT_PPTX_NAME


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
        ctx = text[max(0, m.start() - 90) : m.start()]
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
            p = subprocess.run(
                [pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=30
            )
            if p.returncode == 0 and p.stdout.strip():
                return "\n\n".join(
                    f"[Page {i}]\n{t}" for i, t in enumerate(p.stdout.split("\f"), 1) if t.strip()
                ), ""
        except Exception:
            pass
    return "", "pdf_extraction_unavailable_or_empty"


def _discover_pdf_figures(
    path: pathlib.Path, source_rel: str, max_figs: int = 12
) -> list[dict[str, Any]]:
    """Auto-discover embedded figure bounding boxes (rect_pt) and nearby captions in a source PDF
    so the agent can directly issue verified `pdf_crop` specs without guessing coordinates."""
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
                    xref = im[0]
                    for r in pg.get_image_rects(xref):
                        ir = r & pr
                        if ir.is_empty or ir.width < 80 or ir.height < 65:
                            continue
                        if any(
                            abs(ir.x0 - s.x0) < 8
                            and abs(ir.y0 - s.y0) < 8
                            and abs(ir.x1 - s.x1) < 8
                            and abs(ir.y1 - s.y1) < 8
                            for s in seen_rects
                        ):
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
                    figs.append(
                        {
                            "source_rel": source_rel,
                            "page": pno,
                            "rect_pt": [
                                round(float(ir.x0), 1),
                                round(float(ir.y0), 1),
                                round(float(ir.x1), 1),
                                round(float(ir.y1), 1),
                            ],
                            "size_pt": [round(float(ir.width), 1), round(float(ir.height), 1)],
                            "nearby_caption": nearby,
                        }
                    )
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


def _inspect_pptx(path: pathlib.Path) -> tuple[dict[str, Any], str]:
    """Inspect .pptx master layouts, slide dimensions, and existing slides (python-pptx or stdlib XML)."""
    pptx_mod = try_import_optional("pptx")
    if pptx_mod is not None:
        try:
            prs = pptx_mod.Presentation(str(path))
            layouts = []
            for idx, lay in enumerate(prs.slide_layouts):
                phs = [{"idx": ph.placeholder_format.idx, "name": ph.name} for ph in lay.placeholders]
                layouts.append({"index": idx, "name": lay.name, "placeholders": phs})
            slides = []
            for sidx, sl in enumerate(prs.slides, 1):
                texts = []
                title_txt = ""
                if sl.shapes.title and sl.shapes.title.has_text_frame:
                    title_txt = sl.shapes.title.text_frame.text.strip()
                for sh in sl.shapes:
                    if sh.has_text_frame:
                        t = sh.text_frame.text.strip()
                        if t:
                            texts.append(t)
                notes_txt = ""
                if sl.has_notes_slide and sl.notes_slide.notes_text_frame:
                    notes_txt = sl.notes_slide.notes_text_frame.text.strip()
                slides.append(
                    {
                        "slide_number": sidx,
                        "layout_name": sl.slide_layout.name if sl.slide_layout else "",
                        "title": title_txt,
                        "text_preview": " | ".join(texts)[:500],
                        "notes_preview": notes_txt[:300],
                        "shape_count": len(sl.shapes),
                        "objects": native.objects(sl),
                    }
                )
            return {
                "masters": native.catalog(prs),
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
            layout_files = sorted(
                [n for n in names if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n)]
            )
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
                slides.append(
                    {
                        "slide_number": sidx,
                        "layout_name": "",
                        "title": txts[0] if txts else "",
                        "text_preview": " | ".join(txts)[:500],
                        "notes_preview": "",
                        "shape_count": sum(1 for _ in sroot.iter(f"{{{P_NS}}}sp")),
                    }
                )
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


def _write_stdlib_pptx(
    pptx_path: pathlib.Path, deck_title: str, slides_spec: list[dict[str, Any]]
) -> None:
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
        ct_overrides.append(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
        ct_overrides.append(
            f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
        )
        rid = f"rId{i + 1}"
        pres_rels.append(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
        )
        sld_id_lst.append(f'<p:sldId id="{255 + i}" r:id="{rid}"/>')

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '<Default Extension="xml" ContentType="application/xml"/>\n'
        + "\n".join(ct_overrides)
        + "\n</Types>\n"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>\n'
        "</Relationships>\n"
    )
    pres_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<p:presentation xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}">\n'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>\n'
        "<p:sldIdLst>\n" + "\n".join(sld_id_lst) + "\n</p:sldIdLst>\n"
        '<p:sldSz cx="12192000" cy="6858000" type="screen16x9"/>\n'
        '<p:notesSz cx="6858000" cy="9144000"/>\n'
        "</p:presentation>\n"
    )
    pres_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        + "\n".join(pres_rels)
        + "\n</Relationships>\n"
    )
    master_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<p:sldMaster xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}">'
        '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        "</p:sldMaster>\n"
    )
    master_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>\n'
        "</Relationships>\n"
    )
    layout_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<p:sldLayout xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}" type="obj" preserve="1">'
        '<p:cSld name="Title and Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
        "</p:sldLayout>\n"
    )
    layout_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>\n'
        "</Relationships>\n"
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
            notes = evidence.format_speaker_notes(sl.get("speaker_notes", ""))
            bullet_paras = (
                "".join(
                    f'<a:p><a:r><a:rPr lang="en-US" sz="1800"/><a:t>• {xml_escape(b)}</a:t></a:r></a:p>'
                    for b in bullets
                )
                or '<a:p><a:r><a:rPr lang="en-US" sz="1800"/><a:t> </a:t></a:r></a:p>'
            )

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
                "</p:spTree></p:cSld></p:sld>\n"
            )
            slide_rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>\n'
                f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/>\n'
                "</Relationships>\n"
            )
            notes_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<p:notes xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}"><p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
                f'<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{xml_escape(notes)}</a:t></a:r></a:p></p:txBody></p:sp>'
                "</p:spTree></p:cSld></p:notes>\n"
            )
            notes_rels = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{idx}.xml"/>\n'
                "</Relationships>\n"
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml.encode("utf-8"))
            zf.writestr(f"ppt/slides/_rels/slide{idx}.xml.rels", slide_rels.encode("utf-8"))
            zf.writestr(f"ppt/notesSlides/notesSlide{idx}.xml", notes_xml.encode("utf-8"))
            zf.writestr(f"ppt/notesSlides/_rels/notesSlide{idx}.xml.rels", notes_rels.encode("utf-8"))


def _plan_time(spec, total):
    """Use the same timeline for the audit, handout, evidence map and CSV."""
    import math

    minutes = float(spec.get("time_budget_minutes") or 0)
    if not math.isfinite(minutes) or minutes < 0:
        raise ValueError("Use a non-negative talk duration")
    budget = round(minutes * 60, 2)
    reserve = float(spec.get("reserve_seconds", 60 if minutes >= 3 else 0))
    if (
        not math.isfinite(reserve)
        or reserve < 0
        or (budget and reserve >= budget)
        or (not budget and reserve)
    ):
        raise ValueError("Review the question period and total talk duration")
    usable = round(budget - reserve, 2)
    planned = {
        int(sl.get("slide_number", i)): sl
        for i, sl in enumerate(spec["slides"], 1)
        if isinstance(sl, dict)
    }
    rows = []
    for i in range(1, total + 1):
        sl = planned.get(i, {})
        explicit = sl.get("seconds")
        if explicit is not None and (
            isinstance(explicit, bool) or not math.isfinite(float(explicit)) or float(explicit) <= 0
        ):
            raise ValueError(f"p{i}: use positive seconds")
        raw = sl.get("speaker_notes", "")
        if isinstance(raw, dict):
            raw = " ".join(
                str(raw.get(k) or "")
                for k in ("transition", "emphasis", "text" if raw.get("text") else "notes")
            )
        text = evidence.strip_staging_numbers(str(raw))
        count = len(re.findall(r"[A-Za-z0-9]+", text)) + round(
            0.65 * len(re.findall(r"[\u4e00-\u9fff]", text))
        )
        estimate = round(count / 2.25, 1)
        rows.append(
            dict(
                page=i,
                role=sl.get("narrative_role", ""),
                planned_seconds=round(float(explicit), 2) if explicit is not None else None,
                allocation="explicit" if explicit is not None else ("shared" if budget else "notes"),
                estimated_oral_seconds=estimate,
                notes_word_equivalents=count,
            )
        )
    remaining = max(0, round(usable - sum(r["planned_seconds"] or 0 for r in rows), 2))
    needed = sum(r["planned_seconds"] is None for r in rows)
    at = 0.0
    for row in rows:
        if row["planned_seconds"] is None:
            row["planned_seconds"] = (
                round(remaining / needed, 2) if budget else row["estimated_oral_seconds"]
            )
            remaining = round(remaining - row["planned_seconds"], 2)
            needed -= 1
        row["start_seconds"] = at
        at = round(at + row["planned_seconds"], 2)
        row["end_seconds"] = at
        row["cue"] = (
            "review allocation"
            if row["planned_seconds"] <= 0 and budget
            else (
                "shorten notes"
                if row["estimated_oral_seconds"] > row["planned_seconds"] * 1.15 + 2
                else ""
            )
        )
    summary = dict(
        budget_seconds=budget,
        reserve_seconds=reserve,
        usable_seconds=usable,
        planned_seconds=at,
        estimated_oral_seconds=round(sum(r["estimated_oral_seconds"] for r in rows), 1),
        notes_word_equivalents=sum(r["notes_word_equivalents"] for r in rows),
        deviation_pct=round(abs(at - usable) / usable * 100, 1) if usable else 0,
    )
    return rows, summary


def _check_relationships(archive, names):
    """Resolve internal package relationships relative to the owning XML part."""
    from urllib.parse import unquote, urlsplit
    import posixpath

    issues = []
    for part in sorted(n for n in names if n.endswith(".rels")):
        base = posixpath.dirname(posixpath.dirname(part))
        ids = set()
        links = ET.fromstring(archive.read(part))
        for rel in links:
            rid = rel.get("Id")
            if not rid or rid in ids:
                issues.append(f"relationship ID missing or repeated in {part}")
            ids.add(rid)
            if rel.get("TargetMode") == "External":
                continue
            target = unquote(urlsplit(rel.get("Target", "")).path)
            resolved = posixpath.normpath(posixpath.join(base, target)).lstrip("/")
            if resolved not in names:
                issues.append(f"missing target {resolved} in {part}")
        owner = posixpath.join(base, posixpath.basename(part)[:-5])
        if owner in names and owner.endswith(".xml"):
            nodes = ET.fromstring(archive.read(owner))
            for el in nodes.iter():
                for key, val in el.attrib.items():
                    if (
                        key.startswith(
                            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
                        )
                        and val
                        and val not in ids
                    ):
                        issues.append(f"unresolved relationship {val} in {owner}")
    return issues


def audit_deck(path, spec, inp, preview):
    audit = {"issues": [], "pages": []}
    issues = audit["issues"]
    mod = try_import_optional("pptx")
    if not mod:
        issues.append("native inspection requires python-pptx")
        return audit
    doc = mod.Presentation(str(path))
    W, H = doc.slide_width, doc.slide_height
    editing = spec.get("mode") == "edit_existing"
    ref = spec.get("starting_deck_rel" if editing else "template_rel")
    old = None
    if ref:
        old = mod.Presentation(str(inp / ref))
        if (W, H) != (old.slide_width, old.slide_height):
            issues.append("page size changed")
        with zipfile.ZipFile(path) as now, zipfile.ZipFile(inp / ref) as before:
            parts = [
                k
                for k in before.namelist()
                if k.startswith(("ppt/slideMasters/", "ppt/theme/", "ppt/slideLayouts/"))
                and k.endswith(".xml")
            ]
            import xml.etree.ElementTree as ET

            def xml(k, z):
                return ET.canonicalize(z.read(k).decode("utf8"), strip_text=True)

            changed = [k for k in parts if k not in now.namelist() or xml(k, now) != xml(k, before)]
            audit.update(template_parts=len(parts), template_parts_changed=changed)
            if changed:
                issues.append("master, layout or theme changed; inspect page-audit")
    elif editing:
        issues.append("missing starting deck")
    planned = {int(sl.get("slide_number", i)): sl for i, sl in enumerate(spec["slides"], 1)}
    timeline, summary = _plan_time(spec, len(doc.slides))
    audit.update(pacing=summary, timeline=timeline)

    def signature(sl):
        return native.snapshot(sl)

    for n, sl in enumerate(doc.slides, 1):
        item = planned.get(n, {})
        page = dict(
            page=n,
            layout=sl.slide_layout.name,
            master=str(sl.slide_layout.slide_master.part.partname),
            planned_seconds=timeline[n - 1]["planned_seconds"],
            sources=item.get("source_anchors", []),
            figures=[sh.name for sh in sl.shapes if sh.shape_type == 13],
        )
        if editing and old and n <= len(old.slides) and n not in planned:
            page["untouched_xml"] = signature(sl) == signature(old.slides[n - 1])
            if not page["untouched_xml"]:
                issues.append(f"p{n}: untouched slide XML changed")
        if item and not editing:
            layout, _ = native.select_layout(doc, item, n)
            if sl.slide_layout != layout:
                issues.append(f"p{n}: layout mismatch")
        native.inspect_page(sl, item, page, issues, n, inp)
        visible = " ".join(sh.text for sh in sl.shapes if sh.has_text_frame)
        if item.get("title") and evidence.norm(native.strip_md_bold(item["title"])) not in evidence.norm(
            visible
        ):
            issues.append(f"p{n}: title not written")
        if item.get("image_rel") and not page["figures"]:
            issues.append(f"p{n}: missing image")
        for sh in sl.shapes:
            if not (
                sh.has_table
                or sh.has_chart
                or sh.shape_type == 13
                or (sh.has_text_frame and sh.text.strip())
            ):
                continue
            if any(v is None for v in (sh.left, sh.top, sh.width, sh.height)):
                continue
            if (
                min(sh.left, sh.top) < -25000
                or sh.left + sh.width > W + 25000
                or sh.top + sh.height > H + 25000
            ):
                page.setdefault("outside", []).append(sh.name)
        if page.get("outside"):
            issues.append(f"p{n}: inspect bounds")
        audit["pages"].append(page)
    if summary["budget_seconds"] and summary["planned_seconds"] > summary["usable_seconds"] + 0.01:
        issues.append("timing exceeds usable talk budget")
    if any(row["cue"] == "review allocation" for row in timeline):
        issues.append("no speaking time left for an unassigned slide")
    if preview.get("pdf_file"):
        pdf = try_import_optional("pymupdf")
        if pdf:
            with pdf.open(str(path.parent / preview["pdf_file"])) as rendered:
                audit["pdf_pages"] = len(rendered)
                if len(rendered) != len(doc.slides):
                    issues.append("PDF page count mismatch")
                for n, pg in enumerate(rendered):
                    if n >= len(audit["pages"]):
                        break
                    native.pdf_check(pg, audit["pages"][n], n + 1, issues)
                    audit["pages"][n]["pdf_text_length"] = len(pg.get_text().strip())
                    if pg.get_pixmap(matrix=pdf.Matrix(0.4, 0.4)).is_unicolor:
                        issues.append(f"p{n + 1}: single-color PDF page")
    return audit


def _build_pptx_deck(
    pptx_path: pathlib.Path,
    spec: dict[str, Any],
    input_dir: pathlib.Path,
    strict: bool = True,
) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Build or locally edit a real `.pptx` using python-pptx (preserving masters/layouts) or stdlib fallback."""
    mode = str(spec.get("mode", "from_template")).strip().lower()
    template_rel = str(spec.get("template_rel", "")).strip()
    starting_rel = str(spec.get("starting_deck_rel", "")).strip()
    deck_title = str(spec.get("deck_title", "Academic Presentation")).strip()
    slides_spec = spec.get("slides", [])
    diffs: list[dict[str, Any]] = []
    notes: list[str] = []

    pptx_mod = try_import_optional("pptx")
    pptx_util = try_import_optional("pptx.util")
    if pptx_mod is None or pptx_util is None:
        _write_stdlib_pptx(pptx_path, deck_title, slides_spec)
        notes.append(
            "python-pptx not installed locally; emitted standards-compliant OpenXML PPTX via pure-stdlib writer."
        )
        return "stdlib_ooxml", diffs, notes

    Presentation = pptx_mod.Presentation
    Inches = pptx_util.Inches
    Pt = pptx_util.Pt

    src_pptx: pathlib.Path | None = None
    if mode == "edit_existing" and (not starting_rel or not (input_dir / starting_rel).is_file()):
        if strict:
            raise ValueError("edit_existing requires valid starting_deck_rel")
        notes.append("starting_deck_rel missing; falling back to from_template mode.")
        mode = "from_template"
    if mode == "edit_existing" and starting_rel and (input_dir / starting_rel).is_file():
        src_pptx = input_dir / starting_rel
    elif template_rel and (input_dir / template_rel).is_file():
        src_pptx = input_dir / template_rel

    if mode not in ("edit_existing", "from_template"):
        if strict:
            raise ValueError("unknown mode")
        notes.append(f"unknown mode {mode!r}; defaulting to from_template.")
        mode = "from_template"
    if mode == "from_template" and template_rel and not src_pptx:
        if strict:
            raise ValueError("template file missing")
        notes.append(f"template_rel {template_rel!r} missing; using default 16:9 widescreen master.")
    if src_pptx is not None:
        prs = Presentation(str(src_pptx))
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    accent_rgb = native.extract_theme_accent_rgb(prs) if src_pptx else (0x12, 0x64, 0x71)

    if mode == "edit_existing" and src_pptx is not None:
        # Preserve untouched slides byte-for-byte in structure; update targeted slides by slide_number
        for sl_spec in slides_spec:
            snum = int(sl_spec.get("slide_number", 0))
            if 1 <= snum <= len(prs.slides):
                sl = prs.slides[snum - 1]
                before_title = (
                    sl.shapes.title.text_frame.text.strip()
                    if (sl.shapes.title and sl.shapes.title.has_text_frame)
                    else ""
                )
                before_hash = native.snapshot(sl)
                patches = native.patch(sl, sl_spec, input_dir)
                if sl_spec.get("image_rel") or sl_spec.get("transfer") or sl_spec.get("pdf_crop"):
                    raise ValueError(
                        "use from_template for image placement or transfer; no destructive replacement"
                    )
                if (
                    sl_spec.get("title")
                    and sl.shapes.title
                    and sl.shapes.title.has_text_frame
                    and sl_spec["title"] != before_title
                ):
                    sl.shapes.title.text_frame.text = str(sl_spec["title"]).strip()
                bullets = [str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()]
                if bullets:
                    body_ph = None
                    for ph in sl.placeholders:
                        if (
                            ph.placeholder_format.idx != 0
                            and ph.has_text_frame
                            and int(ph.placeholder_format.type) in (2, 4, 7)
                            and sl_spec.get("body_idx", ph.placeholder_format.idx)
                            == ph.placeholder_format.idx
                        ):
                            body_ph = ph
                            break
                    if body_ph is not None:
                        tf = body_ph.text_frame
                        tf.clear()
                        for bi, btxt in enumerate(bullets):
                            p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                            p.text = native.keep_units(btxt)
                if sl_spec.get("speaker_notes") and not sl_spec.get("keep_notes"):
                    ns = sl.notes_slide
                    ns.notes_text_frame.text = evidence.format_speaker_notes(sl_spec["speaker_notes"])
                diffs.append(
                    {
                        "slide_number": snum,
                        "action": "localized_update",
                        "object_edits": patches,
                        "before_sha256": before_hash,
                        "after_sha256": native.snapshot(sl),
                        "before_title": before_title,
                        "after_title": sl.shapes.title.text if sl.shapes.title else before_title,
                        "reason": str(sl_spec.get("edit_reason", "Targeted academic update")),
                    }
                )
            elif snum == len(prs.slides) + 1:
                if (
                    sl_spec.get("patches")
                    or sl_spec.get("chart")
                    or sl_spec.get("image_rel")
                    or sl_spec.get("transfer")
                    or sl_spec.get("pdf_crop")
                ):
                    raise ValueError("use from_template to add media pages")
                lay_idx = min(int(sl_spec.get("layout_index", 1)), max(0, len(prs.slide_layouts) - 1))
                sl = prs.slides.add_slide(prs.slide_layouts[lay_idx])
                if sl.shapes.title and sl.shapes.title.has_text_frame:
                    sl.shapes.title.text_frame.text = str(sl_spec.get("title", "")).strip()
                bullets = [str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()]
                for ph in sl.placeholders:
                    if ph.placeholder_format.idx != 0 and ph.has_text_frame and bullets:
                        tf = ph.text_frame
                        tf.clear()
                        for bi, btxt in enumerate(bullets):
                            p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                            p.text = native.keep_units(btxt)
                        break
                if sl_spec.get("speaker_notes"):
                    sl.notes_slide.notes_text_frame.text = evidence.format_speaker_notes(
                        sl_spec["speaker_notes"]
                    )
                diffs.append(
                    {
                        "slide_number": len(prs.slides),
                        "action": "added_slide",
                        "after_title": str(sl_spec.get("title", "")),
                        "reason": str(sl_spec.get("edit_reason", "Added required slide")),
                    }
                )
    else:
        # Remove template sample slides if starting from a template with placeholder slides, preserving masters & layouts
        while len(prs.slides) > 0:
            rId = prs.slides._sldIdLst[0].rId
            prs.part.drop_rel(rId)
            del prs.slides._sldIdLst[0]

        for idx, sl_spec in enumerate(slides_spec, 1):
            if not isinstance(sl_spec, dict):
                continue
            try:
                layout, lay_idx = native.select_layout(prs, sl_spec, idx)
            except Exception as exc:
                if strict:
                    raise
                layouts_list = prs.slide_masters[0].slide_layouts
                lay_idx = 0 if (idx == 1 or len(layouts_list) == 1) else min(1, len(layouts_list) - 1)
                layout = layouts_list[lay_idx]
                notes.append(f"Slide {idx}: layout fallback ({exc}); used layout[{lay_idx}].")
            sl = prs.slides.add_slide(layout)
            W, H = int(prs.slide_width), int(prs.slide_height)
            is_cover_sl = idx == 1 and (
                lay_idx == 0
                or "title slide" in (layout.name or "").lower()
                or "cover" in (layout.name or "").lower()
            )
            if any(
                sl_spec.get(k)
                for k in ("chart", "table", "image_rel", "transfer", "pdf_crop", "kpi_cards")
            ):
                is_cover_sl = False
            if sl.shapes.title and sl.shapes.title.has_text_frame:
                native.format_title_safely(
                    prs, sl.shapes.title, str(sl_spec.get("title", "")).strip(), is_cover=is_cover_sl
                )

            bullets = [str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()]
            if not sl.shapes.title and sl_spec.get("title"):
                heading = sl.shapes.add_textbox(
                    int(0.055 * W), int(0.04 * H), int(0.89 * W), int(0.14 * H)
                )
                heading.text_frame.word_wrap = True
                heading.text_frame.text = native.strip_md_bold(str(sl_spec["title"])).strip()
                heading.text_frame.paragraphs[0].font.size = Pt(24)
                heading.text_frame.paragraphs[0].font.bold = True
            if src_pptx is None and sl.shapes.title is not None and not is_cover_sl:
                native.set_shape_rect(sl.shapes.title, *native.box(prs, [0.055, 0.038, 0.89, 0.138]))
            kpi_y_top = native.add_kpi_strip(prs, sl, sl_spec.get("kpi_cards"), accent_rgb=accent_rgb)
            if sl_spec.get("body_idx") is not None:
                try:
                    native.slot(sl, sl_spec["body_idx"])
                    if sl_spec.get("media_idx") == sl_spec.get("body_idx"):
                        raise ValueError("body and media share a slot")
                except Exception as exc:
                    if strict:
                        raise
                    notes.append(f"Slide {idx}: body_idx fallback ({exc}).")
                    sl_spec = dict(sl_spec)
                    sl_spec.pop("body_idx", None)
            placed_body = False
            body = None
            for ph in sl.placeholders:
                if (
                    ph.placeholder_format.idx != 0
                    and ph.has_text_frame
                    and int(ph.placeholder_format.type) in (2, 4, 7)
                    and sl_spec.get("body_idx", ph.placeholder_format.idx) == ph.placeholder_format.idx
                ):
                    if (
                        idx >= 2
                        and W > int(11.5 * 914400)
                        and ph.width is not None
                        and ph.width < int(0.80 * W)
                        and not any(
                            sl_spec.get(k)
                            for k in ("chart", "table", "image_rel", "transfer", "pdf_crop")
                        )
                        and "body_idx" not in sl_spec
                    ):
                        new_pw = min(int(0.89 * W), W - int(ph.left or 0) - int(0.05 * W))
                        native.set_shape_rect(ph, width=new_pw)
                    m_body_pt = native.infer_master_style_pt(prs, "bodyStyle", level=1, fallback=24.0)
                    fit_pt = (
                        None
                        if (idx == 1 and lay_idx == 0)
                        else native.compute_adaptive_body_pt(
                            bullets,
                            int(ph.width or 0),
                            int(ph.height or 0),
                            master_pt=m_body_pt,
                            floor_pt=14.5,
                        )
                    )
                    tf = ph.text_frame
                    tf.word_wrap = True
                    tf.clear()
                    for bi, btxt in enumerate(bullets):
                        p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                        native.write_bullet_paragraph(p, btxt, font_pt=fit_pt)
                    body = ph
                    placed_body = True
                    break
            if not placed_body and bullets and sl_spec.get("body_idx") is not None:
                if strict:
                    raise ValueError("selected body placeholder incompatible")
                notes.append(f"Slide {idx}: body placeholder incompatible; using clean textbox.")
            if not placed_body and bullets:
                y_tb = float(kpi_y_top) if kpi_y_top else 0.24
                tb_w, tb_h = int(0.87 * W), int((0.88 - y_tb) * H)
                body = tb = sl.shapes.add_textbox(int(0.06 * W), int(y_tb * H), tb_w, tb_h)
                tf = tb.text_frame
                tf.word_wrap = True
                tb_pt = (
                    native.compute_adaptive_body_pt(bullets, tb_w, tb_h, master_pt=18.0, floor_pt=13.5)
                    or 17.0
                )
                for bi, btxt in enumerate(bullets):
                    p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    native.write_bullet_paragraph(p, f"• {btxt}", font_pt=tb_pt)

            try:
                native.render_content(
                    prs,
                    sl,
                    input_dir,
                    spec,
                    sl_spec,
                    body if (placed_body or bullets) else None,
                    bool(bullets),
                    kpi_y_top=kpi_y_top,
                    accent_rgb=accent_rgb,
                )
            except Exception as exc:
                if strict:
                    raise
                notes.append(f"Slide {idx}: media skipped ({exc}).")
            if src_pptx is None:
                native.format_plain_slide(
                    prs, sl, sl_spec, body, is_cover_sl, idx, len(slides_spec), accent_rgb
                )
            native.add_source_footer(prs, sl, sl_spec, idx, len(slides_spec))
            if sl_spec.get("speaker_notes"):
                sl.notes_slide.notes_text_frame.text = evidence.format_speaker_notes(
                    sl_spec["speaker_notes"]
                )

            diffs.append(
                {
                    "slide_number": idx,
                    "action": "created_from_layout",
                    "master_index": sl_spec.get("master_index", 0),
                    "transfer": sl_spec.get("transfer"),
                    "layout_index": lay_idx,
                    "after_title": str(sl_spec.get("title", "")),
                    "reason": str(sl_spec.get("narrative_role", "slide")),
                }
            )

    pptx_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(pptx_path))
    return "python_pptx", diffs, notes


def _verify_pptx_package(
    pptx_path: pathlib.Path, expected_min_slides: int
) -> tuple[bool, int, list[str]]:
    errs: list[str] = []
    if not pptx_path.is_file():
        return False, 0, [f"{pptx_path.name} missing"]
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = set(zf.namelist())
            if len(names) != len(zf.namelist()):
                errs.append("Duplicate PPTX parts")
            errs.extend(_check_relationships(zf, names))
            for req in ("[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml"):
                if req not in names:
                    errs.append(f"pptx_missing_part:{req}")
            if "ppt/presentation.xml" in names:
                ET.fromstring(zf.read("ppt/presentation.xml"))
            slide_files = sorted(n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n))
            for sf in slide_files:
                ET.fromstring(zf.read(sf))
            if len(slide_files) < expected_min_slides:
                errs.append(
                    f"pptx_slide_count_low: actual={len(slide_files)} < expected={expected_min_slides}"
                )
            return (len(errs) == 0), len(slide_files), errs
    except Exception as exc:
        return False, 0, [f"pptx_corrupt:{type(exc).__name__}"]


def _find_soffice() -> str | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    if os.name == "nt":
        candidates = []
        for env_k in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_k)
            if base:
                for sub in (
                    "Programs/LibreOffice/program/soffice.com",
                    "LibreOffice/program/soffice.com",
                    "LibreOffice/program/soffice.exe",
                ):
                    candidates.append(pathlib.Path(base) / sub)
        for cand in candidates:
            if cand.is_file():
                return str(cand)
    return None


def _render_pdf_to_pngs_pymupdf(
    pdf_path: pathlib.Path, output_dir: pathlib.Path, stem: str, dpi: int = 150
) -> list[str]:
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
        out_names: list[str] = []
        scale = dpi / 72.0
        with fitz.open(str(pdf_path)) as doc:
            for idx, pg in enumerate(doc, 1):
                pix = pg.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                nm = f"{stem}-slide-{idx:02d}.png"
                pix.save(str(output_dir / nm))
                out_names.append(nm)
        return out_names
    except Exception:
        return []


def _try_render_previews(
    pptx_path: pathlib.Path, output_dir: pathlib.Path, skip: bool = False
) -> dict[str, Any]:
    if skip:
        return {"pdf_rendered": False, "png_previews": [], "status": "preview_skipped_by_flag"}
    soffice = _find_soffice()
    info: dict[str, Any] = {
        "pdf_rendered": False,
        "png_previews": [],
        "status": "renderer_unavailable_local",
    }
    if not soffice:
        return info
    try:
        import tempfile

        with tempfile.TemporaryDirectory() as scratch:
            temp = pathlib.Path(scratch)
            env = dict(os.environ)
            if not env.get("HOME"):
                env["HOME"] = str(temp)
            p = subprocess.run(
                [
                    soffice,
                    "-env:UserInstallation=" + (temp / "profile").as_uri(),
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(temp),
                    str(pptx_path.resolve()),
                ],
                capture_output=True,
                timeout=75,
                env=env,
            )
            fresh = temp / (pptx_path.stem + ".pdf")
            if p.returncode or not fresh.is_file():
                info["status"] = "render_failed"
                return info
            shutil.copyfile(fresh, output_dir / fresh.name)
        pdf_path = output_dir / f"{pptx_path.stem}.pdf"
        if p.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 100:
            info["pdf_rendered"] = True
            info["pdf_file"] = pdf_path.name
            info["status"] = "pdf_rendered"
            with tempfile.TemporaryDirectory() as folder:
                png_dir = pathlib.Path(folder)
                pngs = []
                pdftoppm = shutil.which("pdftoppm")
                if pdftoppm:
                    r2 = subprocess.run(
                        [pdftoppm, "-png", "-r", "150", str(pdf_path), str(png_dir / "page")],
                        capture_output=True,
                        timeout=45,
                    )
                    if r2.returncode == 0:
                        for i, src in enumerate(
                            sorted(
                                png_dir.glob("page-*.png"), key=lambda f: int(f.stem.rsplit("-", 1)[1])
                            ),
                            1,
                        ):
                            nm = f"{pptx_path.stem}-slide-{i:02d}.png"
                            shutil.copyfile(src, png_dir / nm)
                            pngs.append(nm)
                if not pngs:
                    pngs = _render_pdf_to_pngs_pymupdf(pdf_path, png_dir, pptx_path.stem, dpi=150)
                for nm in pngs:
                    shutil.copyfile(png_dir / nm, output_dir / nm)
            info["png_previews"] = pngs
            if pngs:
                info["status"] = "pdf_and_png_rendered"
    except Exception as exc:
        info["status"] = f"render_error:{type(exc).__name__}"
    return info


# ---------- Subcommand: init ----------


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (
        (input_dir / "task.md").read_text(encoding="utf-8", errors="replace")
        if (input_dir / "task.md").exists()
        else ""
    )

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
            rec = {
                "source_rel": rel,
                "kind": "unreadable_quarantined",
                "ext": ext,
                "bytes": 0,
                "sha256": sha,
                "readable": False,
                "issue": "empty_file",
            }
            inventory.append(rec)
            unreadable.append(rec)
            continue

        if ext in PPTX_EXTS:
            info, err = _inspect_pptx(p)
            if err:
                rec = {
                    "source_rel": rel,
                    "kind": "unreadable_quarantined",
                    "ext": ext,
                    "bytes": size,
                    "sha256": sha,
                    "readable": False,
                    "issue": err,
                }
                inventory.append(rec)
                unreadable.append(rec)
            else:
                pptx_details.append({"source_rel": rel, **info})
                inventory.append(
                    {
                        "source_rel": rel,
                        "kind": "pptx_deck_or_template",
                        "ext": ext,
                        "bytes": size,
                        "sha256": sha,
                        "readable": True,
                        "issue": "",
                        "slides": info["slide_count"],
                    }
                )
        elif ext == ".pdf":
            txt, err = _extract_pdf_text(p)
            if err or not txt.strip():
                rec = {
                    "source_rel": rel,
                    "kind": "unreadable_quarantined",
                    "ext": ext,
                    "bytes": size,
                    "sha256": sha,
                    "readable": False,
                    "issue": err or "empty_pdf",
                }
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append(
                    {
                        "source_rel": rel,
                        "kind": "source_paper_pdf",
                        "ext": ext,
                        "bytes": size,
                        "sha256": sha,
                        "readable": True,
                        "issue": "",
                    }
                )
                text_blobs.append((rel, txt))
                pdf_figures.extend(_discover_pdf_figures(p, rel))
        elif ext in DOCX_EXTS:
            txt, err = _extract_docx_text(p)
            if err or not txt.strip():
                rec = {
                    "source_rel": rel,
                    "kind": "unreadable_quarantined",
                    "ext": ext,
                    "bytes": size,
                    "sha256": sha,
                    "readable": False,
                    "issue": err,
                }
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append(
                    {
                        "source_rel": rel,
                        "kind": "source_docx",
                        "ext": ext,
                        "bytes": size,
                        "sha256": sha,
                        "readable": True,
                        "issue": "",
                    }
                )
                text_blobs.append((rel, txt))
        elif ext in IMAGE_EXTS:
            image_rels.append(rel)
            inventory.append(
                {
                    "source_rel": rel,
                    "kind": "figure_image_asset",
                    "ext": ext,
                    "bytes": size,
                    "sha256": sha,
                    "readable": True,
                    "issue": "",
                }
            )
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {
                    "source_rel": rel,
                    "kind": "unreadable_quarantined",
                    "ext": ext,
                    "bytes": size,
                    "sha256": sha,
                    "readable": False,
                    "issue": "binary_null_bytes",
                }
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                inventory.append(
                    {
                        "source_rel": rel,
                        "kind": "source_text_or_table",
                        "ext": ext,
                        "bytes": size,
                        "sha256": sha,
                        "readable": True,
                        "issue": "",
                    }
                )
                text_blobs.append((rel, txt))
        else:
            inventory.append(
                {
                    "source_rel": rel,
                    "kind": "companion_asset",
                    "ext": ext,
                    "bytes": size,
                    "sha256": sha,
                    "readable": True,
                    "issue": "",
                }
            )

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
    write_json_lf(
        work_dir / "pptx-inventory.json",
        {
            "case_id": cid,
            "pptx_files": pptx_details,
            "image_assets": image_rels,
            "pdf_figure_candidates": pdf_figures,
        },
    )

    buf = io.StringIO()
    w = csv.DictWriter(
        buf, fieldnames=["source_rel", "kind", "ext", "bytes", "readable", "slides", "issue"]
    )
    w.writeheader()
    for it in inventory:
        w.writerow(
            {
                k: it.get(k, "")
                for k in ("source_rel", "kind", "ext", "bytes", "readable", "slides", "issue")
            }
        )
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
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2400], ""])

    # Surface slide-workorder.json and material.json UNTRUNCATED at top before long papers
    workorder_obj: dict[str, Any] = {}
    priority_blobs = []
    other_blobs = []
    for rel, txt in text_blobs:
        rlow = rel.lower()
        if any(k in rlow for k in ("workorder", "material.json", "requirements.json", "rubric")):
            priority_blobs.append((rel, txt))
            if "workorder" in rlow and rel.endswith(".json"):
                try:
                    wo = json.loads(txt)
                    if isinstance(wo, dict):
                        workorder_obj = wo
                except Exception:
                    pass
        else:
            other_blobs.append((rel, txt))
    if priority_blobs:
        digest.append("## Priority Workorder & Case Metadata (Untruncated)\n")
        for rel, txt in priority_blobs:
            digest.extend([f"### `{rel}`", txt[:6000].rstrip(), ""])

    if pptx_details:
        digest.append("## PPTX Template & Starting-Deck Inventory\n")
        for pd in pptx_details:
            digest.append(
                f"### `{pd['source_rel']}` ({pd['width_in']}x{pd['height_in']} in, `{pd['slide_count']}` slides, `{len(pd['layouts'])}` layouts)"
            )
            digest.append(
                "- Layouts: " + ", ".join(f"[{l['index']}] {l['name']}" for l in pd["layouts"][:12])
            )
            for sl in pd["slides"][:15]:
                digest.append(
                    f"  - Slide {sl['slide_number']} ({sl['layout_name']}): **{sl['title']}** — {sl['text_preview'][:180]}"
                )
            digest.append("")

    if image_rels:
        digest.append(
            "## Available Figure Assets Under `/input/`\n"
            + "\n".join(f"- `{r}`" for r in image_rels)
            + "\n"
        )
    if pdf_figures:
        digest.append("## Auto-Discovered PDF Figure Crop Candidates (`pdf_crop`)\n")
        for fg in pdf_figures[:10]:
            cap_note = f" — nearby: {fg['nearby_caption']}" if fg.get("nearby_caption") else ""
            digest.append(
                f"- `{fg['source_rel']}` p.{fg['page']}: `rect_pt={fg['rect_pt']}` ({fg['size_pt'][0]}x{fg['size_pt'][1]} pt){cap_note}"
            )
        digest.append("")

    budget = 34000
    used = sum(len(x) + 1 for x in digest)
    if other_blobs and used < budget:
        digest.append("## Source Paper & Data Excerpts\n")
        per = max(1200, (budget - used - 500) // max(1, len(other_blobs)))
        for rel, txt in other_blobs:
            digest.extend([f"### `{rel}`", txt[:per].rstrip(), ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    tpl_guess = str(case_obj.get("template") or case_obj.get("target_template") or "").strip()
    if not tpl_guess:
        tpl_guess = next(
            (t["source_rel"] for t in pptx_details if "template" in t["source_rel"].lower()), ""
        )
    start_guess = str(case_obj.get("starting_deck") or case_obj.get("source_deck") or "").strip()
    if not start_guess:
        start_guess = next(
            (t["source_rel"] for t in pptx_details if "starting" in t["source_rel"].lower()), ""
        )
    if not tpl_guess and len(pptx_details) == 1 and not start_guess:
        tpl_guess = pptx_details[0]["source_rel"]
    src_guess = str(case_obj.get("paper") or "").strip() or (
        other_blobs[0][0] if other_blobs else (text_blobs[0][0] if text_blobs else "")
    )
    wo_mode = str(workorder_obj.get("mode") or "").strip().lower()
    if wo_mode not in ("from_template", "edit_existing"):
        wo_mode = "from_template"
    wo_audience = str(
        workorder_obj.get("audience")
        or case_obj.get("audience")
        or "Academic peer reviewers and domain researchers"
    )
    wo_minutes = (
        workorder_obj.get("time_budget_minutes")
        or workorder_obj.get("duration_minutes")
        or case_obj.get("time_budget_minutes")
        or case_obj.get("duration_minutes")
    )
    if not wo_minutes:
        m_min = re.search(r"(\d+)\s*[-\s]?(?:min|minute)", wo_audience + " " + task_md, re.I)
        wo_minutes = int(m_min.group(1)) if m_min else 10
    wo_slides = (
        workorder_obj.get("slide_count_target")
        or workorder_obj.get("slide_count")
        or case_obj.get("slide_count_target")
        or case_obj.get("slide_count")
        or 6
    )
    starter = {
        "case_id": cid,
        "mode": wo_mode,
        "template_rel": tpl_guess,
        "starting_deck_rel": start_guess,
        "output_pptx_name": _resolve_pptx_name({}, case_obj),
        "deck_title": "Academic Presentation Title",
        "audience": wo_audience,
        "time_budget_minutes": wo_minutes,
        "slide_count_target": wo_slides,
        "slides": [
            {
                "slide_number": 1,
                "layout_index": 0,
                "narrative_role": "title_and_core_thesis",
                "title": "Research Title & Core Contribution",
                "bullets": ["Concise key problem and headline result grounded verbatim in source."],
                "image_rel": "",
                "seconds": 60,
                "speaker_notes": "Introduce the research motivation, dataset scope, and headline takeaway clearly.",
                "source_anchors": [
                    {
                        "source_rel": src_guess,
                        "locator": "Abstract",
                        "quote": "Verbatim quote from source paper.",
                    }
                ],
                "uncertainty_note": "State scope boundaries honestly.",
            }
        ],
        "omitted_items": [],
        "backup_qa": [],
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
            "uncertainty": [
                "Initial presentation inventory checkpoint; editable PPTX not yet generated."
            ],
        },
        case_obj,
    )
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)
    print(
        f"INIT OK: case_id={cid} files={len(inventory)} pptx={len(pptx_details)} imgs={len(image_rels)}"
    )
    return 0


def _render_verify_script(expected_slides: int, pptx_name: str = DEFAULT_PPTX_NAME) -> str:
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
    for req in ("result.json", PPTX_NAME, "slide-plan-table.csv", "speaker-notes.md", "slide-diff-ledger.json"):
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
    if not audit_p.is_file():errs.append("missing_input_audit")
    checks=out/"delivery-hashes.json"
    if not checks.is_file():errs.append("missing_delivery_hashes")
    else:
        for f,h in json.loads(checks.read_text(encoding="utf8")).items():
            fp=out/f
            if not fp.is_file() or sha256_file(fp)!=h:errs.append("missing_or_changed:"+f)
    if audit_p.is_file():
        audit = json.loads(audit_p.read_text(encoding="utf-8"))
        for rec in audit.get("input_files", []):
            fp = inp / rec["source_rel"]
            if not fp.is_file() or sha256_file(fp) != rec["sha256"]:
                errs.append(f"input_hash_changed:{{rec['source_rel']}}")
    if errs:
        print("VERIFY FAIL:", len(errs), errs[:5])
        return 1
    if json.loads((out/"validation.json").read_text("utf8")).get("review_required"):
        print("VERIFY REVIEW: readable deck only. Inspect unresolved evidence and page flags.")
        return 0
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

    fatal_errors: list[str] = []
    strict_issues: list[str] = []
    warnings: list[str] = []

    slides_spec = spec.get("slides") if isinstance(spec.get("slides"), list) else []
    if not slides_spec:
        fatal_errors.append("slides[] must contain at least one planned slide.")

    def _soft(msg: str) -> None:
        strict_issues.append(msg)
        warnings.append(msg)

    target_n = spec.get("slide_count_target")
    if (
        isinstance(target_n, int)
        and target_n > 0
        and spec.get("mode", "from_template") != "edit_existing"
    ):
        if len(slides_spec) != target_n:
            _soft(
                f"slide_count_mismatch: slides[] has {len(slides_spec)} slides, expected slide_count_target={target_n}"
            )

    # Load readable source texts for verbatim quote & numeric grounding
    source_texts: dict[str, str] = {}
    for it in m_index.get("inventory", []):
        rel = it.get("source_rel", "")
        try:
            p = evidence.source(input_dir, rel)
        except Exception as exc:
            _soft(str(exc))
            continue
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
            try:
                source_texts[rel] = evidence.deck_text(p)
            except Exception as exc:
                warnings.append(f"unable to read slide text: {rel}: {exc}")
        if it.get("sha256") and sha256_file(p) != it["sha256"]:
            _soft("source changed since init: " + rel)
    ledger = []
    seen = set()
    for key in ("starting_deck_rel", "template_rel"):
        if spec.get(key):
            try:
                evidence.source(input_dir, spec[key])
            except Exception as exc:
                _soft(str(exc))

    slides_grounded = 0
    slides_strict_verified = 0
    for idx, sl in enumerate(slides_spec, 1):
        if not isinstance(sl, dict):
            _soft(f"slide[{idx}]: must be a JSON object")
            continue
        snum = sl.get("slide_number", idx)
        title = str(sl.get("title", "")).strip()
        role = str(sl.get("narrative_role", "")).strip()
        notes = evidence.format_speaker_notes(sl.get("speaker_notes", ""))
        bullets = [str(b).strip() for b in sl.get("bullets", []) if str(b).strip()]
        if bullets and notes and evidence.notes_jaccard(bullets, notes) > 0.72:
            warnings.append(
                f"Slide {snum}: speaker_notes closely mirrors bullets (Jaccard>0.72); add oral transition/context."
            )
        specific = spec.get("mode") == "edit_existing" and (sl.get("patches") or sl.get("chart"))
        if (
            type(snum) != int
            or snum < 1
            or snum in seen
            or (spec.get("mode") != "edit_existing" and snum != idx)
        ):
            _soft(f"invalid or duplicate slide number {snum}")
        else:
            seen.add(snum)
        if sl.get("patches") and (sl.get("title") or sl.get("bullets")):
            _soft("patches cannot be mixed with full title/body replacement")
        if spec.get("mode") != "edit_existing" and sl.get("patches"):
            _soft("patches require edit_existing")
        if not title and not specific:
            _soft(f"Slide {snum}: missing title")
        if not role:
            _soft(f"Slide {snum}: missing narrative_role")
        if (
            not notes
            and not specific
            and not (spec.get("mode") == "edit_existing" and sl.get("keep_notes"))
        ):
            _soft(f"Slide {snum}: missing speaker_notes")
        if len(bullets) > 6:
            _soft(
                f"Slide {snum}: {len(bullets)} bullets exceeds readability cap (<=6) — avoid wall-of-text dumps"
            )
        body_str = " ".join(bullets)
        word_cnt = len(re.findall(r"[A-Za-z0-9]+", body_str))
        cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", body_str))
        if word_cnt > 140 or cjk_cnt > 280:
            _soft(
                f"Slide {snum}: overly dense slide body (words={word_cnt}, cjk={cjk_cnt}); compress to concise talking points"
            )

        # Real asset check
        img_rel = str(sl.get("image_rel", "")).strip()
        if img_rel:
            norm_img = img_rel[2:] if img_rel.startswith("./") else img_rel
            if PLACEHOLDER_IMG_RE.search(norm_img):
                _soft(f"Slide {snum}: placeholder image `{img_rel}` forbidden")
            elif not (input_dir / norm_img).is_file():
                _soft(f"Slide {snum}: image_rel `{img_rel}` not found under /input/")

        try:
            ledger.append(dict(evidence.check_slide(sl, source_texts, input_dir), slide=snum))
            slides_grounded += 1
            problem = (ledger[-1].get("table") or {}).get("header_review")
            if problem:
                _soft(f"Slide {snum}: original headers retained. Review {problem}")
            else:
                slides_strict_verified += 1
        except Exception as exc:
            _soft(f"Slide {snum}: {exc}")
            fb_spans = []
            declared = sl.get("source_anchors") or []
            for anc in declared:
                try:
                    fb_spans.append(evidence.locate(source_texts[anc["source_rel"]], anc))
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
            if fb_spans and len(fb_spans) == len(declared):
                slides_grounded += 1
            ledger.append(
                {"slide": snum, "anchors": fb_spans, "metrics": [], "links": [], "warning": str(exc)}
            )
    write_json_lf(output_dir / "claim-source-map.json", ledger)
    answer_text = ""
    if args.answer_file and pathlib.Path(args.answer_file).is_file():
        answer_text = (
            pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace").strip()
        )

    overclaims = _has_unnegated_claim(
        "\n".join(
            [
                answer_text,
                *[
                    evidence.format_speaker_notes(s.get("speaker_notes", ""))
                    + " "
                    + str(s.get("uncertainty_note", ""))
                    for s in slides_spec
                    if isinstance(s, dict)
                ],
            ]
        )
    )
    if overclaims:
        _soft(f"overclaim_detected: {overclaims}")

    def failure(messages):
        write_json_lf(
            output_dir / "validation.json",
            {"passed": False, "errors": messages, "warnings": warnings, "case_id": cid},
        )
        write_json_lf(
            output_dir / "result.json",
            adapt_result_to_contract(
                {"case_id": cid, "status": "partial", "exceptions": messages}, case_obj
            ),
        )
        print("Build stopped:", str(messages[:4])[:1200])
        return 1

    # Bug #2 fix: NEVER abort before building .pptx unless slides_spec is truly empty!
    if fatal_errors:
        return failure(fatal_errors)

    # Build PPTX (auto-aligning filename from output_contract or default, 100% non-blocking in default mode)
    pptx_name = _resolve_pptx_name(spec, case_obj)
    pptx_path = output_dir / pptx_name
    try:
        backend_used, diffs, build_notes = _build_pptx_deck(
            pptx_path, spec, input_dir, strict=bool(args.strict)
        )
    except Exception as exc:
        if args.strict:
            return failure([str(exc)])
        warnings.append(f"python_pptx_fallback: {exc}")
        _write_stdlib_pptx(pptx_path, str(spec.get("deck_title", "Academic Presentation")), slides_spec)
        backend_used, diffs, build_notes = (
            "stdlib_ooxml",
            [
                {"slide_number": i, "action": "stdlib_fallback", "after_title": str(s.get("title", ""))}
                for i, s in enumerate(slides_spec, 1)
                if isinstance(s, dict)
            ],
            [],
        )
    if len(diffs) != len(slides_spec):
        _soft("slide numbering gap or missing diff; inspect spec")
    warnings.extend(build_notes)

    expected_min = len(slides_spec) if spec.get("mode", "from_template") != "edit_existing" else 1
    pptx_ok, actual_slides, pptx_errs = _verify_pptx_package(pptx_path, expected_min)
    if not pptx_ok:
        fatal_errors.extend(pptx_errs)

    preview_info = _try_render_previews(
        pptx_path, output_dir, skip=(not pptx_ok or bool(getattr(args, "no_preview", False)))
    )

    if isinstance(target_n, int) and target_n > 0 and target_n != actual_slides:
        _soft(f"actual_slide_count={actual_slides}, expected={target_n}")
    if not preview_info.get("pdf_rendered") and not getattr(args, "no_preview", False):
        warnings.append("PDF not rendered; verify LibreOffice availability in runtime container.")
    try:
        quality = audit_deck(pptx_path, spec, input_dir, preview_info)
    except Exception as exc:
        quality = {"issues": [f"page_audit_warning:{exc}"], "pages": []}
        warnings.append(f"page_audit_warning:{exc}")

    # Automatic 2-pass fixfit overflow repair on from_template decks when PDF shows genuine body clipping/overflow
    fixfit_log: list[dict[str, Any]] = []
    if (
        spec.get("mode", "from_template") != "edit_existing"
        and preview_info.get("pdf_rendered")
        and backend_used == "python_pptx"
    ):
        for pass_i in (1, 2):
            bad_pages = sorted(
                {
                    int(m.group(1))
                    for iss in quality.get("issues", [])
                    if ("text extends beyond the PDF page" in iss or "PDF text mismatch" in iss)
                    for m in [re.match(r"^p(\d+):", iss)]
                    if m
                }
            )
            if not bad_pages:
                break
            import tempfile

            with tempfile.TemporaryDirectory() as scratch:
                trial = pathlib.Path(scratch) / pptx_name
                shutil.copyfile(pptx_path, trial)
                repairs = native.fixfit_slides(trial, bad_pages, pass_idx=pass_i)
                if not repairs:
                    break
                info = _try_render_previews(trial, trial.parent)
                if not info.get("pdf_rendered"):
                    break
                candidate = audit_deck(trial, spec, input_dir, info)
                if candidate.get("pdf_pages") != actual_slides or not set(candidate["issues"]) < set(
                    quality["issues"]
                ):
                    break
                for filename in (pptx_name, info["pdf_file"], *info["png_previews"]):
                    shutil.copyfile(trial.parent / filename, output_dir / filename)
                preview_info, quality = info, candidate
                fixfit_log.extend(repairs)
    quality["fixfit_repairs"] = fixfit_log

    # Stitch all rendered slide PNGs into one crisp contact sheet in BOTH /app/work/ and /app/output/
    if preview_info.get("png_previews"):
        cs_meta = native.render_deck_contact_sheet(
            [output_dir / nm for nm in preview_info["png_previews"]],
            work_dir / "deck_contact_sheet.png",
        )
        if cs_meta:
            shutil.copyfile(work_dir / "deck_contact_sheet.png", output_dir / "deck_contact_sheet.png")
            preview_info["contact_sheet"] = cs_meta

    # Auto-align rendered PDF filename if output_contract expects a specific PDF path
    if preview_info.get("pdf_rendered") and preview_info.get("pdf_file"):
        contract_map = case_obj.get("output_contract", {}) if isinstance(case_obj, dict) else {}
        if isinstance(contract_map, dict):
            pdf_cands: list[str] = []
            for cv in contract_map.values():
                if isinstance(cv, dict):
                    pdf_cands.append(
                        str(cv.get("value") or cv.get("default") or cv.get("path") or "").strip()
                    )
                elif isinstance(cv, str):
                    pdf_cands.append(cv.strip())
                elif isinstance(cv, list):
                    pdf_cands.extend(str(x).strip() for x in cv if isinstance(x, str))
            for cval in pdf_cands:
                bn = pathlib.Path(cval).name if cval.lower().endswith(".pdf") else ""
                if bn and bn != preview_info["pdf_file"]:
                    shutil.copyfile(output_dir / preview_info["pdf_file"], output_dir / bn)
                    preview_info["pdf_file"] = bn
                    break

    rows = quality.get("timeline", [])
    pacing = quality.get("pacing", {})
    if pacing.get("deviation_pct", 0) > 15:
        warnings.append("pacing_drift: compare assigned time with talk-timing.csv")
    if any(r.get("cue") for r in rows):
        warnings.append("Review the spoken duration of the marked slides in talk-timing.csv")
    if preview_info.get("png_previews") and len(preview_info["png_previews"]) != actual_slides:
        quality["issues"].append("Preview count differs from slide count")
    for qiss in quality.get("issues", []):
        _soft("audit:" + qiss)
    times = {row["page"]: row["planned_seconds"] for row in rows}
    tbuf = io.StringIO()
    tw = csv.DictWriter(
        tbuf,
        fieldnames=[
            "page",
            "role",
            "start_seconds",
            "end_seconds",
            "planned_seconds",
            "allocation",
            "estimated_oral_seconds",
            "notes_word_equivalents",
            "cue",
        ],
    )
    tw.writeheader()
    tw.writerows(rows)
    write_text_lf(output_dir / "talk-timing.csv", tbuf.getvalue())
    chart_file = io.StringIO()
    cell_writer = csv.DictWriter(
        chart_file,
        fieldnames=["page", "source", "cell", "kind", "expected", "cache", "workbook", "match"],
    )
    cell_writer.writeheader()
    for pg in quality.get("pages", []):
        for record in pg.get("chart_cells", []):
            cell_writer.writerow(dict(record, page=pg["page"]))
    write_text_lf(output_dir / "chart-data-audit.csv", chart_file.getvalue())
    cells_buf = io.StringIO()
    table_writer = csv.DictWriter(cells_buf, fieldnames=["page","source","record","column","display","expected","observed","match"])
    table_writer.writeheader()
    for page in quality.get("pages", []):
        table_writer.writerows(page.get("table_cells",[]))
    write_text_lf(output_dir / "table-cell-audit.csv", cells_buf.getvalue())
    write_json_lf(output_dir / "page-audit.json", quality)
    # Export slide-plan-table.csv
    cbuf = io.StringIO()
    cw = csv.DictWriter(
        cbuf,
        fieldnames=[
            "slide_number",
            "narrative_role",
            "title",
            "planned_seconds",
            "bullet_count",
            "image_rel",
            "anchors_count",
            "uncertainty_note",
        ],
    )
    cw.writeheader()
    for idx, sl in enumerate(slides_spec, 1):
        if isinstance(sl, dict):
            cw.writerow(
                {
                    "slide_number": sl.get("slide_number", idx),
                    "narrative_role": sl.get("narrative_role", ""),
                    "title": sl.get("title", ""),
                    "planned_seconds": times.get(sl.get("slide_number", idx), ""),
                    "bullet_count": len(sl.get("bullets", []) or []),
                    "image_rel": sl.get("image_rel", ""),
                    "anchors_count": len(sl.get("source_anchors", []) or []),
                    "uncertainty_note": sl.get("uncertainty_note", ""),
                }
            )
    write_text_lf(output_dir / "slide-plan-table.csv", cbuf.getvalue())

    # Export speaker-notes.md
    sn_lines = [f"# Speaker Notes & Source Anchors — {spec.get('deck_title', cid)}", ""]
    for idx, sl in enumerate(slides_spec, 1):
        if isinstance(sl, dict):
            sn_lines.append(
                f"## Slide {sl.get('slide_number', idx)}: {sl.get('title', '')} (`{sl.get('narrative_role', '')}`)"
            )
            sn_lines.append(f"- {times.get(sl.get('slide_number', idx), '—')} s")
            sn_lines.append(
                f"- **Speaker Notes**: {evidence.format_speaker_notes(sl.get('speaker_notes', ''))}"
            )
            for anc in sl.get("source_anchors", []) or []:
                if isinstance(anc, dict):
                    sn_lines.append(
                        f'- **Source**: `{anc.get("source_rel", "")}` ({anc.get("locator", "")}) — "{anc.get("quote", "")}"'
                    )
            if sl.get("uncertainty_note"):
                sn_lines.append(f"- **Scope / Uncertainty**: {sl['uncertainty_note']}")
            sn_lines.append("")
    if spec.get("mode") == "edit_existing" and quality.get("pages"):
        sn_lines = ["# Final speaker notes", ""]
        for page in quality["pages"]:
            sn_lines.extend([f"## Slide {page.get('page', '')}", str(page.get("notes", "")), ""])
    omitted = spec.get("omitted_items") if isinstance(spec.get("omitted_items"), list) else []
    if omitted:
        sn_lines.append("## Deliberately Omitted Material (Time Budget Control)")
        for om in omitted:
            sn_lines.append(f"- {om if isinstance(om, str) else json.dumps(om, ensure_ascii=False)}")
        sn_lines.append("")
    bqa = spec.get("backup_qa") if isinstance(spec.get("backup_qa"), list) else []
    if bqa:
        sn_lines.append("## Backup Q&A (Reviewer / Hostile Questions)")
        for qi, qa in enumerate(bqa, 1):
            if isinstance(qa, dict):
                sn_lines.append(
                    f"- **Q{qi}**: {qa.get('question', '')} -> **A**: {qa.get('answer', '')}"
                )
            else:
                sn_lines.append(f"- **Q{qi}**: {qa}")
        sn_lines.append("")
    write_text_lf(output_dir / "speaker-notes.md", "\n".join(sn_lines))

    # Export human-readable & CSV slide-to-source evidence map (directly auditable traceability)
    em_md = [
        f"# Slide-by-Slide Paper Evidence Map — {spec.get('deck_title', cid)}",
        "",
        "| Slide | Role | Seconds | Action Title | Source location | Located quote | Scope | Review |",
        "|---:|---|---:|---|---|---|---|---|",
    ]
    em_rows: list[dict[str, Any]] = []
    for idx, sl in enumerate(slides_spec, 1):
        if not isinstance(sl, dict):
            continue
        snum = sl.get("slide_number", idx)
        record = next((r for r in ledger if r.get("slide") == snum), {})
        verified = record.get("anchors", [])

        def show_loc(a):
            first, last = a["lines"]
            span = f"L{first}" if first == last else f"L{first}–L{last}"
            loc = str(a["locator"])
            return f"{a['source']} ({loc})" if loc == span else f"{a['source']} ({loc}, {span})"

        locs = " | ".join(show_loc(a) for a in verified)
        quotes = " | ".join(a["quote"] for a in verified)
        warning = record.get("warning", "")
        secs = times.get(snum, "")
        fields = (
            snum,
            sl.get("narrative_role", ""),
            secs,
            sl.get("title", ""),
            locs,
            quotes,
            sl.get("uncertainty_note", ""),
            warning or "OK",
        )
        em_md.append(
            "| " + " | ".join(str(f).replace("|", "&#124;").replace("\n", " ") for f in fields) + " |"
        )
        em_rows.append(
            {
                "slide_number": snum,
                "narrative_role": sl.get("narrative_role", ""),
                "planned_seconds": secs,
                "title": sl.get("title", ""),
                "source_locators": locs,
                "verbatim_quotes": quotes,
                "review": warning,
                "verified_anchors": len(verified),
                "uncertainty_note": sl.get("uncertainty_note", ""),
            }
        )
    write_text_lf(output_dir / "evidence-map.md", "\n".join(em_md) + "\n")
    ebuf = io.StringIO()
    ew = csv.DictWriter(
        ebuf,
        fieldnames=[
            "slide_number",
            "narrative_role",
            "planned_seconds",
            "title",
            "source_locators",
            "verbatim_quotes",
            "uncertainty_note",
            "verified_anchors",
            "review",
        ],
    )
    ew.writeheader()
    ew.writerows(em_rows)
    write_text_lf(output_dir / "evidence-map.csv", ebuf.getvalue())

    write_json_lf(output_dir / "slide-diff-ledger.json", diffs)
    write_json_lf(output_dir / "deck-spec.snapshot.json", spec)
    write_text_lf(output_dir / "verify_pptx_deck.py", _render_verify_script(expected_min, pptx_name))

    provenance = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pptx_backend": backend_used,
        "actual_slide_count": actual_slides,
        "preview_rendering": preview_info,
        "input_files": [
            {
                "source_rel": it["source_rel"],
                "sha256": it["sha256"],
                "readable": it.get("readable", True),
            }
            for it in m_index.get("inventory", [])
        ],
    }
    write_json_lf(output_dir / "input-provenance-audit.json", provenance)

    effective_errors = (fatal_errors + strict_issues) if args.strict else list(fatal_errors)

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
    review_required = bool(strict_issues or backend_used != "python_pptx" or build_notes)
    raw_status = "completed" if pptx_ok and not effective_errors and not review_required else "partial"
    final_status = map_status_to_enum(raw_status, status_enum) if status_enum else raw_status

    deliverables = [
        "result.json",
        pptx_name,
        "page-audit.json",
        "table-cell-audit.csv",
        "claim-source-map.json",
        "evidence-map.md",
        "evidence-map.csv",
        "slide-plan-table.csv",
        "talk-timing.csv",
        "chart-data-audit.csv",
        "deck-spec.snapshot.json",
        "speaker-notes.md",
        "slide-diff-ledger.json",
        "input-provenance-audit.json",
        "operations-log.json",
        "validation.json",
        "verify_pptx_deck.py",
    ]
    if preview_info.get("contact_sheet"):
        deliverables.append("deck_contact_sheet.png")
    if preview_info.get("pdf_rendered") and preview_info.get("pdf_file"):
        deliverables.append(preview_info["pdf_file"])
    deliverables.extend(preview_info.get("png_previews", []))

    ev_cov = {
        "slides_total": len(slides_spec),
        "slides_with_verified_anchors": slides_grounded,
        "slides_strict_evidence_passed": slides_strict_verified,
        "coverage_ratio": round(slides_strict_verified / max(1, len(slides_spec)), 3),
        "anchor_coverage_ratio": round(slides_grounded / max(1, len(slides_spec)), 3),
        "evidence_map_files": ["evidence-map.md", "evidence-map.csv", "claim-source-map.json"],
    }
    current_pngs = set(preview_info.get("png_previews", []))
    candidate_pngs = {f.name for f in output_dir.glob(pptx_path.stem + "-slide-*.png") if f.is_file()}
    render_chk = {
        "excluded_previews": sorted(candidate_pngs - current_pngs),
        "pptx_verified": pptx_ok,
        "pdf_rendered": bool(preview_info.get("pdf_rendered")),
        "png_count": len(preview_info.get("png_previews", [])),
        "pdf_pages": quality.get("pdf_pages",0),
        "checked_table_values": sum(pg.get("table_readback",{}).get("verified_cells",0) for pg in quality.get("pages",[])),
        "contact_sheet": "deck_contact_sheet.png" if preview_info.get("contact_sheet") else None,
        "fixfit_repairs": len(fixfit_log),
        "overlap_candidates": sum(
            len(p.get("overlap_candidates", [])) for p in quality.get("pages", [])
        ),
    }

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": final_status,
        "mode": spec.get("mode", "from_template"),
        "deck_title": spec.get("deck_title", ""),
        "audience": spec.get("audience") or case_obj.get("audience",""),
        "time_budget_minutes": spec.get("time_budget_minutes"),
        "slide_count": actual_slides,
        "actual_slide_count": actual_slides,
        "primary_pptx": pptx_name,
        "pptx_backend": backend_used,
        "preview_rendering": preview_info,
        "evidence_coverage": ev_cov,
        "render_checks": render_chk,
        "editable_source": pptx_path.name,
        "export_artifact": preview_info.get("pdf_file"),
        "content_map": quality["pages"],
        "compliance_checks": {
            "file_verified": pptx_ok,
            "audit": "page-audit.json",
            "problems": effective_errors,
            "warnings": warnings,
        },
        "slides_plan": slides_spec,
        "change_records": diffs,
        "pacing": quality.get("pacing"),
        "fixfit_repairs": fixfit_log,
        "omitted_items": omitted,
        "backup_qa": bqa,
        "exceptions": spec.get("exceptions", []),
        "summary": answer_text
        or f"Built {actual_slides} slides with {backend_used}. Review page-audit.json, evidence-map.md, and claim-source-map.json.",
        "deliverables": deliverables,
        "sources": [it["source_rel"] for it in m_index.get("inventory", []) if it.get("readable")],
        "uncertainty": list(warnings),
    }
    extra_cf = spec.get("contract_fields")
    if isinstance(extra_cf, dict):
        for k, v in extra_cf.items():
            if k not in base_result:
                base_result[k] = v

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    contract_chk = validate_harness_contract(
        output_dir / "result.json", case_path if case_path.exists() else None, work_dir
    )
    if not contract_chk.get("valid", True):
        c_errs = [f"contract:{x}" for x in contract_chk.get("errors", [])]
        warnings.extend(c_errs)
        review_required = True
        if args.strict:
            effective_errors.extend(c_errs)
        base_result.update(status="partial", exceptions=list(dict.fromkeys(effective_errors + c_errs)))
        write_json_lf(output_dir / "result.json", adapt_result_to_contract(base_result, case_obj))

    validation = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "passed": len(effective_errors) == 0,
        "status": "PASS" if len(effective_errors) == 0 else "FAIL",
        "errors": effective_errors,
        "warnings": warnings,
        "review_required": review_required or not contract_chk.get("valid", True),
        "soft_guardrail_flags": strict_issues,
        "pptx_verified": pptx_ok,
        "actual_slide_count": actual_slides,
        "preview_status": preview_info["status"],
    }
    # An editable slide plan can be reused for the current work order only after checking every slide.
    if spec.get("case_id") and spec["case_id"] != cid:
        validation["plan_binding"] = {
            "from": spec["case_id"],
            "to": cid,
            "verified": bool(
                slides_spec
                and not review_required
                and not effective_errors
                and pptx_ok
                and m_index.get("case_id") == cid
                and slides_strict_verified == len(slides_spec)
                and all(item.get("source_anchors") for item in slides_spec)
            ),
        }
    write_json_lf(output_dir / "validation.json", validation)

    sealed = {f: sha256_file(output_dir / f) for f in deliverables if (output_dir / f).is_file()}
    write_json_lf(output_dir / "delivery-hashes.json", sealed)

    if effective_errors:
        print(f"BUILD FAIL: {len(effective_errors)} error(s): {effective_errors[:5]}. See validation.json.")
        return 1 if args.strict else 0
    if review_required:
        print(f"BUILD REVIEW: {actual_slides} slides. See validation.json and evidence-map.csv.")
        return 1 if args.strict else 0
    print(
        f"BUILD PASS: case_id={cid} slides={actual_slides} backend={backend_used} preview={preview_info['status']} warnings={len(warnings)}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build editable research presentations and verify the slide content (v3.4.2)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Inventory papers, figures, templates, and starting decks.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)

    p_build = sub.add_parser(
        "build", help="Build or edit editable PPTX, verify fidelity, and render previews."
    )
    p_build.add_argument("--spec", required=True)
    p_build.add_argument("--answer-file", default="")
    p_build.add_argument("--case", required=True)
    p_build.add_argument("--input", required=True)
    p_build.add_argument("--index", required=True)
    p_build.add_argument("--work", required=True)
    p_build.add_argument("--output", required=True)
    p_build.add_argument("--strict", action="store_true")
    p_build.add_argument(
        "--no-preview",
        action="store_true",
        help="Skip headless LibreOffice PDF/PNG rendering for fast unit/ablation tests.",
    )

    args = parser.parse_args(argv)
    from core_guardrails import run_checked

    return run_checked(args, cmd_init if args.command == "init" else cmd_build)


if __name__ == "__main__":
    sys.exit(main())
