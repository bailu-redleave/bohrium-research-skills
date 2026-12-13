#!/usr/bin/env python3
"""Non-blocking academic presentation helpers (v3.0.0):
- Output contract .pptx filename resolution
- Structured speaker_notes formatting
- Bold lead-in bullet formatting (preserving master font theme)
- Native editable PPTX tables (CSV or inline headers+rows) & CSV charts
- PyMuPDF PDF figure cropping (aspect-ratio-locked)
- Non-blocking 2-pass PDF overflow fixfit repair & deck contact sheet
- Independent template-inheritance & image aspect-ratio distortion auditor
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import contextlib
import csv
import math
import pathlib
import re
from typing import Any

DEFAULT_PPTX_NAME = "academic-presentation.pptx"


def resolve_pptx_name(spec: dict[str, Any], case_obj: dict[str, Any]) -> str:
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
                if bn:
                    return bn
    return DEFAULT_PPTX_NAME


def format_speaker_notes(raw: Any) -> str:
    if isinstance(raw, dict):
        parts = []
        for k, lbl in (("transition", "Transition"), ("emphasis", "Emphasis"), ("backup", "Backup")):
            v = str(raw.get(k) or "").strip()
            if v:
                parts.append(f"{lbl}: {v}")
        extra = str(raw.get("text") or raw.get("notes") or "").strip()
        if extra:
            parts.append(extra)
        return " | ".join(parts)
    return str(raw or "").strip()


def write_bullet_paragraph(p: Any, text: str, font_pt: float | None = None) -> None:
    """Write bullet text with automatic bold lead-in ('Key metric: value') while inheriting master font."""
    s = str(text or "").strip()
    p.text = ""
    m = re.match(r"^([^:：]{2,36}[:：])\s+(.+)$", s)
    if m:
        r1 = p.add_run()
        r1.text = m.group(1) + " "
        r1.font.bold = True
        r2 = p.add_run()
        r2.text = m.group(2)
        if font_pt:
            try:
                from pptx.util import Pt
                r1.font.size = Pt(font_pt)
                r2.font.size = Pt(font_pt)
            except ImportError:
                pass
    else:
        r = p.add_run()
        r.text = s
        if font_pt:
            try:
                from pptx.util import Pt
                r.font.size = Pt(font_pt)
            except ImportError:
                pass


def insert_picture_fit(slide: Any, img_path: pathlib.Path, left: int, top: int, max_w: int, max_h: int) -> Any:
    """Insert picture strictly aspect-ratio-locked inside [left, top, max_w, max_h] without distortion."""
    iw, ih = 1600, 1000
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
        with Image.open(img_path) as im:
            iw, ih = im.size
    except Exception:
        pass
    aspect = iw / max(1.0, float(ih))
    w = max_w
    h = int(w / aspect)
    if h > max_h:
        h = max_h
        w = int(h * aspect)
    dx = left + max(0, (max_w - w) // 2)
    dy = top + max(0, (max_h - h) // 2)
    return slide.shapes.add_picture(str(img_path), dx, dy, width=w)


def crop_pdf_figure(input_dir: pathlib.Path, work_dir: pathlib.Path, cfg: dict[str, Any], tag: str) -> pathlib.Path | None:
    """Render a crisp 220-DPI PNG crop from a source paper PDF page + rect_pt."""
    src_rel = str(cfg.get("source_rel") or "").strip()
    if not src_rel:
        return None
    pdf_p = (input_dir / src_rel).resolve()
    if not pdf_p.is_file():
        return None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
        with fitz.open(str(pdf_p)) as doc:
            pno = max(0, min(len(doc) - 1, int(cfg.get("page", 1)) - 1))
            pg = doc[pno]
            rect_pt = cfg.get("rect_pt")
            clip = fitz.Rect(rect_pt) if (isinstance(rect_pt, list) and len(rect_pt) == 4) else pg.rect
            mat = fitz.Matrix(220.0 / 72.0, 220.0 / 72.0)
            pix = pg.get_pixmap(matrix=mat, clip=clip, alpha=False)
            out_p = work_dir / f"pdf_crop_{tag}.png"
            out_p.parent.mkdir(parents=True, exist_ok=True)
            pix.save(str(out_p))
            return out_p
    except Exception:
        return None


def add_native_table(slide: Any, area: tuple[int, int, int, int], input_dir: pathlib.Path, cfg: dict[str, Any]) -> Any:
    """Add a clean, content-proportional native editable PPTX table (inline headers/rows or CSV)."""
    try:
        from pptx.dml.color import RGBColor
        from pptx.util import Pt
    except ImportError:
        return None

    if cfg.get("source_rel"):
        fp = (input_dir / str(cfg["source_rel"])).resolve()
        if not fp.is_file():
            return None
        with fp.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, delimiter="\t" if fp.suffix.lower() == ".tsv" else ",")
            cols = cfg.get("columns") or list(reader.fieldnames or [])
            raw_rows = list(reader)[: int(cfg.get("max_rows", 8))]
            headers = [str(c) for c in cols]
            rows = [[str(r.get(c, "")).strip() for c in cols] for r in raw_rows]
    else:
        headers = [str(h) for h in cfg.get("headers", [])]
        rows = [[str(c) for c in row] for row in cfg.get("rows", [])]
    if not headers or not rows:
        return None
    ncols = len(headers)
    norm_rows = [(r + [""] * max(0, ncols - len(r)))[:ncols] for r in rows]
    nrows = len(norm_rows) + 1
    x, y, w, h = area
    row_h = min(h, int(max(1, nrows) * 390000))
    gf = slide.shapes.add_table(nrows, ncols, x, y, w, row_h)
    tbl = gf.table
    col_lens = [max(4, min(26, max([len(headers[ci])] + [len(r[ci]) for r in norm_rows]))) for ci in range(ncols)]
    tot = max(1, sum(col_lens))
    widths = [max(int(w * 0.08), int(w * (cl / tot))) for cl in col_lens]
    widths[0] = max(1, widths[0] + (w - sum(widths)))
    for ci, cw in enumerate(widths):
        tbl.columns[ci].width = cw
    body_pt = 9.5 if (ncols >= 6 or nrows >= 8) else (11.0 if (ncols >= 5 or nrows >= 7) else 12.0)
    for ci, htxt in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor(0x1E, 0x3A, 0x5F)
        cell.text_frame.word_wrap = True
        p = cell.text_frame.paragraphs[0]
        p.text = htxt
        p.font.bold = True
        p.font.size = Pt(body_pt)
        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for ri, row in enumerate(norm_rows, 1):
        bg = RGBColor(0xF3, 0xF6, 0xFA) if ri % 2 == 1 else RGBColor(0xFF, 0xFF, 0xFF)
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.text_frame.word_wrap = True
            p = cell.text_frame.paragraphs[0]
            p.text = val
            p.font.size = Pt(body_pt)
            if ci == 0:
                p.font.bold = True
            p.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
    return gf


def add_native_chart(slide: Any, area: tuple[int, int, int, int], input_dir: pathlib.Path, cfg: dict[str, Any]) -> Any:
    """Add a native editable python-pptx Bar/Line chart backed by CSV or inline categories/series."""
    try:
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
    except ImportError:
        return None

    cats: list[str] = []
    series_map: dict[str, list[float]] = {}
    if cfg.get("source_rel"):
        fp = (input_dir / str(cfg["source_rel"])).resolve()
        if not fp.is_file():
            return None
        with fp.open(encoding="utf-8-sig", newline="") as fh:
            reader = list(csv.DictReader(fh, delimiter="\t" if fp.suffix.lower() == ".tsv" else ","))
        if not reader:
            return None
        cat_col = str(cfg.get("category_col") or list(reader[0].keys())[0])
        val_cols = list(cfg.get("value_cols") or [k for k in reader[0].keys() if k != cat_col][:3])
        cats = [str(r.get(cat_col, "")) for r in reader[:12]]
        for vc in val_cols:
            vals = []
            for r in reader[:12]:
                try:
                    vals.append(float(r.get(vc, 0) or 0))
                except Exception:
                    vals.append(0.0)
            series_map[vc] = vals
    else:
        cats = [str(c) for c in cfg.get("categories", [])]
        for s in cfg.get("series", []):
            if isinstance(s, dict) and s.get("name"):
                series_map[str(s["name"])] = [float(v) for v in s.get("values", [])]
    if not cats or not series_map:
        return None
    cd = CategoryChartData()
    cd.categories = cats
    for sn, sv in series_map.items():
        cd.add_series(sn, sv[: len(cats)])
    ctype = XL_CHART_TYPE.LINE_MARKERS if str(cfg.get("chart_type", "")).lower() == "line" else XL_CHART_TYPE.COLUMN_CLUSTERED
    x, y, w, h = area
    gf = slide.shapes.add_chart(ctype, x, y, w, h, cd)
    if cfg.get("title"):
        gf.chart.has_title = True
        gf.chart.chart_title.text_frame.text = str(cfg["title"])
    return gf


def fixfit_pdf_overflow(pptx_path: pathlib.Path, pdf_path: pathlib.Path, pass_idx: int = 1) -> list[dict[str, Any]]:
    """Non-blocking PyMuPDF overflow check + gentle font shrink on overflowing slides."""
    if not pdf_path.is_file() or not pptx_path.is_file():
        return []
    bad_pages: list[int] = []
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
        with fitz.open(str(pdf_path)) as doc:
            for i, pg in enumerate(doc, 1):
                r = pg.rect
                for blk in pg.get_text("blocks"):
                    x0, y0, x1, y1 = blk[:4]
                    if x0 < -2 or y0 < -2 or x1 > r.width + 2 or y1 > r.height + 2:
                        bad_pages.append(i)
                        break
    except Exception:
        return []
    if not bad_pages:
        return []
    repairs: list[dict[str, Any]] = []
    try:
        from pptx import Presentation
        from pptx.util import Pt

        prs = Presentation(str(pptx_path))
        scale = 0.88 if pass_idx == 1 else 0.85
        for pno in sorted(set(bad_pages)):
            if not (1 <= pno <= len(prs.slides)):
                continue
            sl = prs.slides[pno - 1]
            shrunk = 0
            for sh in sl.shapes:
                if not sh.has_text_frame:
                    continue
                for para in sh.text_frame.paragraphs:
                    for run in para.runs:
                        if run.font.size is not None:
                            cur_pt = run.font.size.pt
                            new_pt = max(10.0, round(cur_pt * scale, 1))
                            if new_pt < cur_pt:
                                run.font.size = Pt(new_pt)
                                shrunk += 1
                        else:
                            run.font.size = Pt(14.0 if pass_idx == 1 else 12.0)
                            shrunk += 1
            repairs.append({"pass": pass_idx, "slide_number": pno, "runs_adjusted": shrunk})
        if repairs:
            prs.save(str(pptx_path))
    except Exception:
        return []
    return repairs


def render_deck_contact_sheet(png_paths: list[pathlib.Path], dest: pathlib.Path) -> dict[str, Any] | None:
    if not png_paths:
        return None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageDraw, ImageFont
        resamp = getattr(Image, "Resampling", Image).LANCZOS
        thumbs = []
        for idx, p in enumerate(png_paths[:16], 1):
            if p.is_file():
                with Image.open(p) as raw:
                    im = raw.convert("RGB")
                    im.thumbnail((480, 300), resample=resamp)
                    thumbs.append((f"Slide {idx} ({p.name})", im))
        if not thumbs:
            return None
        cols = 3 if len(thumbs) >= 5 else (2 if len(thumbs) >= 2 else 1)
        rows = math.ceil(len(thumbs) / cols)
        pad, hdr = 12, 22
        cw = max(im.width for _, im in thumbs)
        ch = max(im.height for _, im in thumbs)
        sheet = Image.new("RGB", (cols * (cw + pad) + pad, rows * (ch + hdr + pad) + pad), (245, 247, 250))
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()
        for i, (lbl, im) in enumerate(thumbs):
            r, c = divmod(i, cols)
            x, y = pad + c * (cw + pad), pad + r * (ch + hdr + pad)
            draw.text((x, y + 4), lbl, fill=(15, 23, 42), font=font)
            sheet.paste(im, (x, y + hdr))
            draw.rectangle([x, y + hdr, x + im.width - 1, y + hdr + im.height - 1], outline=(148, 163, 184), width=1)
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(dest)
        return {"contact_sheet": dest.name, "slides": len(thumbs), "size": list(sheet.size)}
    except Exception:
        return None


def audit_template_fidelity(pptx_path: pathlib.Path, template_path: pathlib.Path | None = None) -> dict[str, Any]:
    """Independently inspect the output .pptx for master layout inheritance, slide size, and zero image distortion."""
    report: dict[str, Any] = {
        "pptx_file": pptx_path.name,
        "master_preserved": True,
        "slide_count": 0,
        "layouts_used": [],
        "distorted_images": [],
        "images_checked": 0,
        "zero_image_distortion": True,
    }
    try:
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        import io
        from PIL import Image

        prs = Presentation(str(pptx_path))
        report["slide_count"] = len(prs.slides)
        report["width_in"] = round(prs.slide_width / 914400.0, 2)
        report["height_in"] = round(prs.slide_height / 914400.0, 2)
        if template_path and template_path.is_file():
            tpl = Presentation(str(template_path))
            tpl_layouts = {lay.name for lay in tpl.slide_layouts}
            report["template_dimensions_match"] = (
                abs(prs.slide_width - tpl.slide_width) < 5000 and abs(prs.slide_height - tpl.slide_height) < 5000
            )
        else:
            tpl_layouts = None
        for idx, sl in enumerate(prs.slides, 1):
            lname = sl.slide_layout.name if sl.slide_layout else ""
            report["layouts_used"].append({"slide": idx, "layout": lname})
            if tpl_layouts is not None and lname and lname not in tpl_layouts:
                report["master_preserved"] = False
            for sh in sl.shapes:
                if sh.shape_type == MSO_SHAPE_TYPE.PICTURE and sh.width > 0 and sh.height > 0:
                    try:
                        with Image.open(io.BytesIO(sh.image.blob)) as im:
                            nat_ar = im.width / max(1.0, float(im.height))
                        ren_ar = sh.width / max(1.0, float(sh.height))
                        rel_err = abs(ren_ar - nat_ar) / max(0.001, nat_ar)
                        report["images_checked"] += 1
                        if rel_err > 0.03:
                            report["distorted_images"].append({"slide": idx, "shape": sh.name, "aspect_error_pct": round(rel_err * 100, 2)})
                            report["zero_image_distortion"] = False
                    except Exception:
                        pass
    except Exception as exc:
        report["audit_note"] = f"partial_audit:{type(exc).__name__}"
    return report
