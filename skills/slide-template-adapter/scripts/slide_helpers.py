#!/usr/bin/env python3
"""Non-blocking academic template adaptation & 4:3->16:9 full-object migration helpers (v3.1.0):
- Output contract .pptx filename resolution
- Target master theme accent extraction & semantic layout matching
- Normalized proportional native editable tables (Bug #3 fixed) & CSV/migrated native charts
- Full-object 4:3 -> 16:9 safe-margin coordinate recalculation (tables, charts, pictures, textboxes) with 0% aspect distortion
- Title/footer/master-safe PDF overflow fixfit (Bug #1 fixed: floor >= 13pt, never flattens None sizes)
- Cross-platform LibreOffice + PyMuPDF PNG preview rendering, deck contact sheet, and master/XML fidelity auditor
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import contextlib
import csv
import io
import math
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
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
        req_files = contract.get("required_files")
        if isinstance(req_files, list):
            for rf in req_files:
                s = str(rf or "").strip()
                if s.lower().endswith(".pptx") and "backup" not in s.lower():
                    bn = pathlib.Path(s).name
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


def extract_theme_accent_rgb(prs: Any, fallback: tuple[int, int, int] = (0x1E, 0x3A, 0x5F)) -> tuple[int, int, int]:
    """Read target master theme accent1/dk2 RGB (read-only) so migrated tables inherit target palette."""
    try:
        for rel in prs.slide_masters[0].part.rels.values():
            if "theme" in str(rel.reltype):
                root = ET.fromstring(rel.target_part.blob)
                a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
                for tag in ("accent1", "dk2"):
                    el = root.find(f".//{a_ns}clrScheme/{a_ns}{tag}/{a_ns}srgbClr")
                    if el is not None and el.attrib.get("val") and len(el.attrib["val"]) == 6:
                        hx = el.attrib["val"]
                        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
                        if (0.299 * r + 0.587 * g + 0.114 * b) < 175:
                            return (r, g, b)
    except Exception:
        pass
    return fallback


def compute_proportional_col_widths(col_lens: list[int], total_w: int, min_frac: float = 0.08) -> list[int]:
    """Normalize column widths proportionally so sum(widths) == total_w and col 0 is never crushed to 1 EMU."""
    if not col_lens:
        return []
    ncols = len(col_lens)
    tot = max(1, sum(col_lens))
    eff_min = min(float(min_frac), 0.90 / max(1, ncols))
    raw = [max(eff_min, cl / tot) for cl in col_lens]
    scale = total_w / sum(raw)
    widths = [max(1, int(round(r * scale))) for r in raw]
    rem = total_w - sum(widths)
    if rem != 0:
        widest_idx = max(range(ncols), key=lambda i: widths[i])
        widths[widest_idx] = max(1, widths[widest_idx] + rem)
    return widths


def set_shape_rect(
    sh: Any,
    left: int | None = None,
    top: int | None = None,
    width: int | None = None,
    height: int | None = None,
) -> None:
    """Safely update placeholder/shape geometry without zeroing inherited xfrm height in python-pptx."""
    cur_l, cur_t, cur_w, cur_h = int(sh.left or 0), int(sh.top or 0), int(sh.width or 0), int(sh.height or 0)
    sh.left = cur_l if left is None else int(left)
    sh.top = cur_t if top is None else int(top)
    sh.width = cur_w if width is None else int(width)
    sh.height = cur_h if height is None else int(height)


def infer_master_style_pt(prs: Any, style_tag: str = "bodyStyle", level: int = 1, fallback: float | None = 18.0) -> float | None:
    """Read master p:txStyles/<style_tag>/a:lvl<level>pPr/a:defRPr/@sz (read-only)."""
    try:
        p_ns = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
        a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        root = ET.fromstring(prs.slide_masters[0]._element.xml)
        st = root.find(f".//{p_ns}{style_tag}")
        if st is not None:
            for lv in (level, 1):
                dr = st.find(f"{a_ns}lvl{lv}pPr/{a_ns}defRPr")
                if dr is not None and dr.attrib.get("sz"):
                    return int(dr.attrib["sz"]) / 100.0
    except Exception:
        pass
    return fallback


def compute_adaptive_body_pt(
    bullets: list[str],
    box_w_emu: int,
    box_h_emu: int,
    master_pt: float = 24.0,
    floor_pt: float = 14.0,
) -> float | None:
    """Return None to preserve pure master font inheritance when bullets fit cleanly,
    or a readable scaled pt (>= floor_pt) when master font would overflow the container."""
    if not bullets or box_w_emu <= 0 or box_h_emu <= 0:
        return None
    w_in = box_w_emu / 914400.0
    h_in = box_h_emu / 914400.0
    avail_pt = h_in * 72.0 * 0.88

    def _needed_pt(pt_val: float) -> float:
        cpl = max(14, int((w_in * 72.0) / (pt_val * 0.56)))
        lines = 0
        for b in bullets:
            s = str(b or "").strip()
            eff_len = len(s) + int(0.8 * len(re.findall(r"[\u4e00-\u9fff]", s)))
            lines += max(1, math.ceil(eff_len / float(cpl)))
        return lines * (pt_val * 1.24) + max(0, len(bullets) - 1) * 5.5

    if _needed_pt(master_pt) <= avail_pt:
        return None
    pt = min(master_pt, 24.0)
    while pt > floor_pt + 0.1 and _needed_pt(pt) > avail_pt:
        pt = round(pt - 1.0, 1)
    return max(floor_pt, pt)


def strip_md_bold(text: Any) -> str:
    return re.sub(r"\*\*([^*]+)\*\*", r"\1", str(text or ""))


def cjk_weighted_len(text: Any) -> int:
    s = strip_md_bold(text)
    return len(s) + int(0.8 * len(re.findall(r"[\u4e00-\u9fff]", s)))


def keep_units(t: str) -> str:
    return re.sub(
        r"(?<=\d)[ \t]+(?=(?:µg|μg|mg|kg|mL|μL|µL|[fpnuμµmkMGT]?(?:W|V|A|Pa|J|Hz|Ω|mol|M)|mV|kPa|MPa|ms|min|km|nm|mm|cm|years?|stations?|GHz|MHz|kHz|Hz|mA|mol|ppm|mM|μM|µM|g|h|s|L|V|K|°C|°F|%)(?![A-Za-z]))",
        "\u00a0",
        str(t or ""),
    )


def format_title_safely(prs: Any, title_sh: Any, title_text: str, is_cover: bool = False) -> None:
    """Write title cleanly preserving xfrm height and gently adapting oversized 44pt titles so 2 lines never clip."""
    clean_title = strip_md_bold(title_text).strip()
    W = int(prs.slide_width)
    title_sh.text_frame.word_wrap = True
    if not is_cover and W > int(11.5 * 914400) and (title_sh.width or 0) < int(0.80 * W):
        new_w = min(int(0.89 * W), W - int(title_sh.left or 0) - int(0.05 * W))
        set_shape_rect(title_sh, width=new_w)
    try:
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Pt
        if not is_cover:
            title_sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    except Exception:
        Pt = None
    title_sh.text_frame.text = clean_title
    if not is_cover and Pt is not None:
        m_title_pt = infer_master_style_pt(prs, "titleStyle", level=1, fallback=32.0) or 32.0
        eff_len = cjk_weighted_len(clean_title)
        w_in = max(4.0, (int(title_sh.width or int(0.85 * W))) / 914400.0)
        h_in = max(0.8, (int(title_sh.height or int(1.1 * 914400))) / 914400.0)
        cpl_cur = max(12, int((w_in * 72.0) / (m_title_pt * 0.56)))
        lines_cur = max(1, math.ceil(eff_len / float(cpl_cur)))
        if lines_cur * (m_title_pt * 1.22) > h_in * 72.0 * 0.90:
            cap_pt = 28.0 if eff_len <= 64 else (24.0 if eff_len <= 86 else 21.0)
            target_pt = min(m_title_pt, cap_pt)
            for para in title_sh.text_frame.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(target_pt)


def write_bullet_paragraph(p: Any, text: str, font_pt: float | None = None) -> None:
    """Write bullet text with inline **bold** support and automatic bold lead-in ('Key: value') inheriting target master font."""
    s = keep_units(str(text or "").strip())
    p.text = ""
    try:
        from pptx.util import Pt
    except ImportError:
        Pt = None
    if "**" in s:
        for part in re.split(r"(\*\*[^*]+\*\*)", s):
            if not part:
                continue
            r = p.add_run()
            if len(part) >= 4 and part.startswith("**") and part.endswith("**"):
                r.text = part[2:-2]
                r.font.bold = True
            else:
                r.text = part
            if font_pt and Pt is not None:
                r.font.size = Pt(font_pt)
    else:
        m = re.match(r"^([^:：]{2,36}[:：])\s+(.+)$", s)
        if m:
            r1 = p.add_run()
            r1.text = m.group(1) + " "
            r1.font.bold = True
            r2 = p.add_run()
            r2.text = m.group(2)
            if font_pt and Pt is not None:
                r1.font.size = Pt(font_pt)
                r2.font.size = Pt(font_pt)
        else:
            r = p.add_run()
            r.text = s
            if font_pt and Pt is not None:
                r.font.size = Pt(font_pt)
    if Pt is not None:
        p.space_after = Pt(5)
        p.line_spacing = 1.12


def _svg_blob_to_png(blob: bytes) -> bytes | None:
    head = blob[:512].lstrip()
    if not (head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in blob[:2048])):
        return blob
    try:
        import cairosvg  # type: ignore
        return cairosvg.svg2png(bytestring=blob, scale=2.0)
    except Exception:
        pass
    for cmd_name in ("rsvg-convert", "inkscape"):
        exe = shutil.which(cmd_name)
        if exe:
            try:
                with tempfile.TemporaryDirectory() as td:
                    sp = pathlib.Path(td) / "in.svg"
                    dp = pathlib.Path(td) / "out.png"
                    sp.write_bytes(blob)
                    if cmd_name == "rsvg-convert":
                        r = subprocess.run([exe, "-d", "180", "-p", "180", "-o", str(dp), str(sp)], capture_output=True, timeout=25)
                    else:
                        r = subprocess.run([exe, str(sp), "--export-type=png", f"--export-filename={dp}"], capture_output=True, timeout=25)
                    if r.returncode == 0 and dp.is_file():
                        return dp.read_bytes()
            except Exception:
                pass
    return None


def insert_picture_fit_blob(
    slide: Any,
    blob: bytes,
    left: int,
    top: int,
    max_w: int,
    max_h: int,
    crop: dict[str, float] | None = None,
) -> Any:
    """Insert image bytes strictly aspect-ratio-locked inside [left, top, max_w, max_h] with zero distortion."""
    conv = _svg_blob_to_png(blob)
    if conv is None:
        return None
    blob = conv
    iw, ih = 1600, 1000
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
        with Image.open(io.BytesIO(blob)) as im:
            iw, ih = im.size
    except Exception:
        pass
    c_l = float((crop or {}).get("left", 0.0))
    c_r = float((crop or {}).get("right", 0.0))
    c_t = float((crop or {}).get("top", 0.0))
    c_b = float((crop or {}).get("bottom", 0.0))
    vis_w = max(0.05, 1.0 - max(0.0, c_l) - max(0.0, c_r))
    vis_h = max(0.05, 1.0 - max(0.0, c_t) - max(0.0, c_b))
    aspect = (iw * vis_w) / max(1.0, float(ih) * vis_h)
    w = max_w
    h = int(round(w / aspect))
    if h > max_h:
        h = max_h
        w = int(round(h * aspect))
    dx = left + max(0, (max_w - w) // 2)
    dy = top + max(0, (max_h - h) // 2)
    pic = slide.shapes.add_picture(io.BytesIO(blob), dx, dy, width=w, height=h)
    if crop and any(abs(v) > 1e-5 for v in crop.values()):
        for side in ("left", "right", "top", "bottom"):
            if side in crop:
                try:
                    setattr(pic, f"crop_{side}", float(crop[side]))
                except Exception:
                    pass
    return pic


def insert_picture_fit(slide: Any, img_path: pathlib.Path, left: int, top: int, max_w: int, max_h: int) -> Any:
    """Insert picture file strictly aspect-ratio-locked inside [left, top, max_w, max_h] without distortion."""
    return insert_picture_fit_blob(slide, img_path.read_bytes(), left, top, max_w, max_h)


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
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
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


def add_native_table(
    slide: Any,
    area: tuple[int, int, int, int],
    input_dir: pathlib.Path,
    cfg: dict[str, Any],
    accent_rgb: tuple[int, int, int] = (0x1E, 0x3A, 0x5F),
) -> Any:
    """Add a clean, proportionally normalized native editable PPTX table (Bug #3 fixed)."""
    try:
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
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
    row_h = min(h, int(max(1, nrows) * 420000))
    gf = slide.shapes.add_table(nrows, ncols, x, y, w, row_h)
    gf.name = "Table | " + str(cfg.get("source_rel") or cfg.get("title") or "adapted")
    tbl = gf.table
    col_lens = [max(4, min(32, max([cjk_weighted_len(headers[ci])] + [cjk_weighted_len(r[ci]) for r in norm_rows]))) for ci in range(ncols)]
    widths = compute_proportional_col_widths(col_lens, w, min_frac=0.08)
    for ci, cw in enumerate(widths):
        tbl.columns[ci].width = cw
    per_row_h = max(180000, row_h // max(1, nrows))
    for ri in range(nrows):
        tbl.rows[ri].height = per_row_h
    body_pt = 9.5 if (ncols >= 6 or nrows >= 8) else (11.0 if (ncols >= 5 or nrows >= 7) else 12.5)
    ar, ag, ab = accent_rgb
    for ci, htxt in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = Pt(6)
        cell.margin_right = Pt(6)
        cell.margin_top = Pt(4)
        cell.margin_bottom = Pt(4)
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor(ar, ag, ab)
        cell.text_frame.word_wrap = True
        p = cell.text_frame.paragraphs[0]
        p.text = keep_units(strip_md_bold(htxt))
        p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER
        p.font.bold = True
        p.font.size = Pt(body_pt)
        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for ri, row in enumerate(norm_rows, 1):
        bg = RGBColor(0xF3, 0xF6, 0xFA) if ri % 2 == 1 else RGBColor(0xFF, 0xFF, 0xFF)
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Pt(6)
            cell.margin_right = Pt(6)
            cell.margin_top = Pt(4)
            cell.margin_bottom = Pt(4)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.text_frame.word_wrap = True
            p = cell.text_frame.paragraphs[0]
            p.text = keep_units(strip_md_bold(val))
            p.alignment = PP_ALIGN.LEFT if ci == 0 else (PP_ALIGN.RIGHT if re.match(r"^[+\-]?\d", val.strip()) else PP_ALIGN.CENTER)
            p.font.size = Pt(body_pt)
            if ci == 0:
                p.font.bold = True
            p.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
    return gf


def _resolve_chart_type(ct_key: str, XL_CHART_TYPE: Any) -> Any:
    k = str(ct_key or "column").strip().lower().replace("-", "_").replace(" ", "_")
    return {
        "line": XL_CHART_TYPE.LINE_MARKERS,
        "line_markers": XL_CHART_TYPE.LINE_MARKERS,
        "line_chart": XL_CHART_TYPE.LINE_MARKERS,
        "trend": XL_CHART_TYPE.LINE_MARKERS,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "bar_clustered": XL_CHART_TYPE.BAR_CLUSTERED,
        "horizontal_bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "stacked_bar": XL_CHART_TYPE.BAR_STACKED,
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "column_clustered": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "clustered_column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar_chart": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "stacked_column": XL_CHART_TYPE.COLUMN_STACKED,
        "area": XL_CHART_TYPE.AREA,
        "pie": XL_CHART_TYPE.PIE,
    }.get(k, XL_CHART_TYPE.COLUMN_CLUSTERED)


def add_native_chart(
    slide: Any,
    area: tuple[int, int, int, int],
    input_dir: pathlib.Path,
    cfg: dict[str, Any],
    accent_rgb: tuple[int, int, int] = (0x1E, 0x3A, 0x5F),
) -> Any:
    """Add a native editable python-pptx chart backed by CSV or inline categories/series with target theme palette."""
    try:
        from pptx.chart.data import CategoryChartData
        from pptx.dml.color import RGBColor
        from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
        from pptx.util import Pt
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
        cat_col = str(cfg.get("category_col") or cfg.get("category") or list(reader[0].keys())[0])
        val_cols = list(cfg.get("value_cols") or cfg.get("series") or [k for k in reader[0].keys() if k != cat_col][:3])
        cats = [str(r.get(cat_col, "")) for r in reader[:12]]
        for vc in val_cols:
            vals = []
            for r in reader[:12]:
                try:
                    vals.append(float(str(r.get(vc, 0) or 0).strip().replace(",", "")))
                except Exception:
                    vals.append(0.0)
            series_map[vc] = vals
    else:
        cats = [str(c) for c in cfg.get("categories", [])]
        for s in cfg.get("series", []):
            if isinstance(s, dict) and s.get("name"):
                series_map[str(s["name"])] = [float(str(v).strip().replace(",", "")) for v in s.get("values", [])]
    if not cats or not series_map:
        return None
    cd = CategoryChartData()
    cd.categories = cats
    for sn, sv in series_map.items():
        cd.add_series(sn, sv[: len(cats)])
    ct_key = str(cfg.get("chart_type") or cfg.get("kind") or "column").lower()
    ctype = _resolve_chart_type(ct_key, XL_CHART_TYPE)
    x, y, w, h = area
    gf = slide.shapes.add_chart(ctype, x, y, w, h, cd)
    ch = gf.chart
    ch.has_legend = len(series_map) > 1 or ctype == XL_CHART_TYPE.PIE
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
    palette = [accent_rgb, (0x0F, 0x76, 0x6E), (0xD9, 0x77, 0x06), (0x7C, 0x3A, 0xED), (0x25, 0x63, 0xEB)]
    if ctype != XL_CHART_TYPE.PIE:
        for si, ser in enumerate(ch.series):
            cr, cg, cb = palette[si % len(palette)]
            try:
                if ctype in (XL_CHART_TYPE.LINE, XL_CHART_TYPE.LINE_MARKERS):
                    ser.format.line.color.rgb = RGBColor(cr, cg, cb)
                    ser.format.line.width = Pt(2.25)
                else:
                    ser.format.fill.solid()
                    ser.format.fill.fore_color.rgb = RGBColor(cr, cg, cb)
            except Exception:
                pass
        try:
            ch.category_axis.tick_labels.font.size = Pt(12)
            ch.value_axis.tick_labels.font.size = Pt(11)
            if cfg.get("axis_format"):
                ch.value_axis.tick_labels.number_format = cfg["axis_format"]
            if cfg.get("axis_title"):
                ch.value_axis.has_title = True
                ch.value_axis.axis_title.text_frame.text = strip_md_bold(str(cfg["axis_title"]))
                ch.value_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(12)
        except Exception:
            pass
    if cfg.get("labels", True):
        try:
            plot = ch.plots[0]
            plot.has_data_labels = True
            plot.data_labels.font.size = Pt(12)
            if ctype in (XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.BAR_CLUSTERED):
                plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        except Exception:
            pass
    if ctype == XL_CHART_TYPE.COLUMN_CLUSTERED and cfg.get("labels", True):
        try:
            peak = max(v for vals in series_map.values() for v in vals)
            if peak > 0:
                ch.value_axis.maximum_scale = math.ceil(peak * 1.22) if peak >= 5 else peak * 1.22
        except Exception:
            pass
    if cfg.get("title"):
        ch.has_title = True
        ch.chart_title.text_frame.text = strip_md_bold(str(cfg["title"]))
    return gf


def is_picture_shape(sh: Any) -> bool:
    """Return True for both free Pictures (shape_type==13) and PlaceholderPictures (shape_type==14 with .image)."""
    if getattr(sh, "shape_type", None) == 13:
        return True
    if hasattr(sh, "image"):
        try:
            return bool(sh.image and sh.image.blob)
        except Exception:
            return False
    return False


def choose_target_layout(target_prs: Any, src_slide: Any, slide_idx: int, explicit_idx: int | None = None) -> tuple[Any, int]:
    """Semantically match a source slide's layout onto the target master template's layouts."""
    layouts = list(target_prs.slide_layouts)
    if not layouts:
        raise ValueError("target template has no slide layouts")
    if explicit_idx is not None and 0 <= int(explicit_idx) < len(layouts):
        li = int(explicit_idx)
        return layouts[li], li

    has_table_or_chart = any(
        sh.has_table or sh.has_chart or is_picture_shape(sh)
        for sh, _ in _iter_source_shapes_with_rects(src_slide.shapes)
    )
    text_body_phs = [
        sh for sh in src_slide.shapes
        if sh.is_placeholder and sh.placeholder_format.idx != 0
        and sh.has_text_frame and not sh.has_table and not sh.has_chart
        and int(sh.placeholder_format.type) not in (1, 3, 13, 14, 15, 16)
        and sh.text_frame.text.strip()
    ]
    has_body_text = bool(text_body_phs)

    if slide_idx == 1:
        for i, lay in enumerate(layouts):
            if "title slide" in lay.name.lower() or "cover" in lay.name.lower():
                return lay, i
        return layouts[0], 0
    if has_table_or_chart and not has_body_text:
        for i, lay in enumerate(layouts):
            if "title only" in lay.name.lower():
                return lay, i
    if len(text_body_phs) >= 2:
        for i, lay in enumerate(layouts):
            if "two content" in lay.name.lower() or "comparison" in lay.name.lower():
                return lay, i
    src_name = (src_slide.slide_layout.name if src_slide.slide_layout else "").strip().lower()
    if src_name:
        for i, lay in enumerate(layouts):
            if lay.name.strip().lower() == src_name:
                return lay, i
    for i, lay in enumerate(layouts):
        if "title and content" in lay.name.lower() or "content" in lay.name.lower():
            return lay, i
    li = 1 if len(layouts) > 1 else 0
    return layouts[li], li


def remap_rect_safe(
    src_rect: tuple[int, int, int, int],
    src_dims: tuple[int, int],
    dst_dims: tuple[int, int],
    min_w_frac: float = 0.20,
    min_h_frac: float = 0.20,
) -> tuple[int, int, int, int]:
    """Recalculate a 4:3 (or arbitrary) object bounding box safely onto a 16:9 target slide's content zone.
    Strictly preserves top title band (< 0.215 H) and bottom footer band (> 0.895 H) with 0 edge clipping."""
    sx, sy, sw, sh_emu = src_rect
    src_w, src_h = max(1, src_dims[0]), max(1, src_dims[1])
    dst_w, dst_h = max(1, dst_dims[0]), max(1, dst_dims[1])

    safe_x = int(0.055 * dst_w)
    safe_y = int(0.220 * dst_h)
    safe_w = int(0.890 * dst_w)
    safe_h = int(0.665 * dst_h)

    # Normalize source position inside source content band
    s_cx0, s_cy0 = 0.05 * src_w, 0.20 * src_h
    s_cw, s_ch = max(1.0, 0.90 * src_w), max(1.0, 0.70 * src_h)
    rx = max(0.0, min(0.85, (sx - s_cx0) / s_cw))
    ry = max(0.0, min(0.85, (sy - s_cy0) / s_ch))
    rw = max(min_w_frac, min(1.0 - rx, sw / s_cw))
    rh = max(min_h_frac, min(1.0 - ry, sh_emu / s_ch))

    dx = safe_x + int(round(rx * safe_w))
    dy = safe_y + int(round(ry * safe_h))
    dw = int(round(rw * safe_w))
    dh = int(round(rh * safe_h))

    # Clamp strictly within safe content band
    if dx + dw > safe_x + safe_w:
        dw = max(int(min_w_frac * safe_w), (safe_x + safe_w) - dx)
    if dy + dh > safe_y + safe_h:
        dh = max(int(min_h_frac * safe_h), (safe_y + safe_h) - dy)
    return dx, dy, max(1, dw), max(1, dh)


def migrate_native_chart_object(src_shape: Any, dst_slide: Any, area: tuple[int, int, int, int]) -> tuple[Any | None, dict[str, Any]]:
    """Losslessly migrate a native editable chart (type, categories, all series, axes, legend, data labels) onto target master."""
    try:
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.util import Pt
    except ImportError:
        return None, {}

    src_ch = src_shape.chart
    if len(src_ch.plots) < 1:
        return None, {}
    cats = [str(c.label) for c in src_ch.plots[0].categories]
    series_list = [(str(s.name), [float(v) if v is not None else 0.0 for v in s.values]) for s in src_ch.series]
    if not cats or not series_list:
        return None, {}

    cd = CategoryChartData()
    cd.categories = cats
    for sname, svals in series_list:
        cd.add_series(sname, svals)

    ctype = src_ch.chart_type
    # Ensure supported python-pptx category chart type
    supported = {
        XL_CHART_TYPE.BAR_CLUSTERED, XL_CHART_TYPE.BAR_STACKED,
        XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.COLUMN_STACKED,
        XL_CHART_TYPE.LINE, XL_CHART_TYPE.LINE_MARKERS,
        XL_CHART_TYPE.AREA, XL_CHART_TYPE.PIE,
    }
    if ctype not in supported:
        ctype = XL_CHART_TYPE.COLUMN_CLUSTERED

    x, y, w, h = area
    new_gf = dst_slide.shapes.add_chart(ctype, x, y, w, h, cd)
    new_gf.name = f"Migrated | {src_shape.name}"
    dst_ch = new_gf.chart

    try:
        dst_ch.has_title = bool(src_ch.has_title)
        if src_ch.has_title and src_ch.chart_title.has_text_frame:
            dst_ch.chart_title.text_frame.text = src_ch.chart_title.text_frame.text
    except Exception:
        pass
    try:
        dst_ch.has_legend = bool(src_ch.has_legend)
        if dst_ch.has_legend:
            dst_ch.legend.position = src_ch.legend.position
            dst_ch.legend.include_in_layout = src_ch.legend.include_in_layout
            dst_ch.legend.font.size = Pt(12)
    except Exception:
        pass
    for ax_name in ("category_axis", "value_axis"):
        try:
            old_ax = getattr(src_ch, ax_name)
            new_ax = getattr(dst_ch, ax_name)
            new_ax.tick_labels.font.size = Pt(12)
            if ax_name == "value_axis":
                if old_ax.minimum_scale is not None:
                    new_ax.minimum_scale = old_ax.minimum_scale
                if old_ax.maximum_scale is not None:
                    new_ax.maximum_scale = old_ax.maximum_scale
            if not old_ax.tick_labels.number_format_is_linked:
                new_ax.tick_labels.number_format = old_ax.tick_labels.number_format
            if old_ax.reverse_order:
                new_ax.reverse_order = True
            if old_ax.has_title and old_ax.axis_title.has_text_frame:
                new_ax.has_title = True
                new_ax.axis_title.text_frame.text = old_ax.axis_title.text_frame.text
                new_ax.axis_title.text_frame.paragraphs[0].font.size = Pt(12)
        except Exception:
            pass
    try:
        if src_ch.plots[0].has_data_labels:
            dst_ch.plots[0].has_data_labels = True
            dst_ch.plots[0].data_labels.font.size = Pt(12)
            if src_ch.plots[0].data_labels.number_format:
                dst_ch.plots[0].data_labels.number_format = src_ch.plots[0].data_labels.number_format
    except Exception:
        pass

    return new_gf, {
        "chart_type": str(ctype),
        "categories": len(cats),
        "series": len(series_list),
        "values_preserved": True,
    }


def _iter_source_shapes_with_rects(shapes: Any, off_x: int = 0, off_y: int = 0):
    """Yield (shape, abs_rect) recursively, unwrapping MSO_SHAPE_TYPE.GROUP shapes cleanly."""
    for sh_el in shapes:
        sx = off_x + int(sh_el.left or 0)
        sy = off_y + int(sh_el.top or 0)
        sw = int(sh_el.width or 1)
        sh_emu = int(sh_el.height or 1)
        if getattr(sh_el, "shape_type", None) == 6 and hasattr(sh_el, "shapes"):
            # Unwrap grouped shapes (approximate child offsets relative to group bbox)
            try:
                children = list(sh_el.shapes)
                if children:
                    min_cx = min(int(c.left or 0) for c in children)
                    min_cy = min(int(c.top or 0) for c in children)
                    yield from _iter_source_shapes_with_rects(children, sx - min_cx, sy - min_cy)
            except Exception:
                pass
        else:
            yield sh_el, (sx, sy, sw, sh_emu)


def _allocate_disjoint_slots(
    items_with_rects: list[tuple[str, Any, tuple[int, int, int, int]]],
    region: tuple[int, int, int, int],
    dst_dims: tuple[int, int],
) -> list[tuple[int, int, int, int]]:
    """Allocate strictly disjoint, non-overlapping bounding boxes inside `region` for M migrated media objects."""
    m = len(items_with_rects)
    if m == 0:
        return []
    rx, ry, rw, rh = region
    if m == 1:
        return [region]
    dst_w, dst_h = max(1, dst_dims[0]), max(1, dst_dims[1])
    gap_x = max(1, int(0.018 * dst_w))
    gap_y = max(1, int(0.020 * dst_h))

    centers = [(r[0] + r[2] / 2.0, r[1] + r[3] / 2.0) for _, _, r in items_with_rects]
    x_span = max(c[0] for c in centers) - min(c[0] for c in centers)
    y_span = max(c[1] for c in centers) - min(c[1] for c in centers)

    slots: list[tuple[int, int, int, int]] = [(rx, ry, rw, rh)] * m
    if m <= 3 and x_span >= y_span:
        # Side-by-side horizontal columns sorted by original X center
        order = sorted(range(m), key=lambda i: centers[i][0])
        col_w = max(1, (rw - gap_x * (m - 1)) // m)
        for pos, idx in enumerate(order):
            slots[idx] = (rx + pos * (col_w + gap_x), ry, col_w, rh)
    elif m <= 3:
        # Stacked vertical rows sorted by original Y center
        order = sorted(range(m), key=lambda i: centers[i][1])
        row_h = max(1, (rh - gap_y * (m - 1)) // m)
        for pos, idx in enumerate(order):
            slots[idx] = (rx, ry + pos * (row_h + gap_y), rw, row_h)
    else:
        # Clean 2-column grid sorted top-to-bottom, left-to-right
        cols = 2
        rows = math.ceil(m / float(cols))
        order = sorted(range(m), key=lambda i: (round(centers[i][1] / max(1.0, dst_h * 0.2)), centers[i][0]))
        col_w = max(1, (rw - gap_x * (cols - 1)) // cols)
        row_h = max(1, (rh - gap_y * (rows - 1)) // rows)
        for pos, idx in enumerate(order):
            rr, cc = divmod(pos, cols)
            slots[idx] = (rx + cc * (col_w + gap_x), ry + rr * (row_h + gap_y), col_w, row_h)
    return slots


def migrate_slide_objects(
    src_slide: Any,
    dst_slide: Any,
    src_dims: tuple[int, int],
    dst_dims: tuple[int, int],
    input_dir: pathlib.Path,
    sl_spec: dict[str, Any],
    accent_rgb: tuple[int, int, int],
    has_left_bullets: bool = False,
    has_two_text_cols: bool = False,
) -> dict[str, int]:
    """Migrate all non-title objects (tables, charts, pictures, textboxes — including content-placeholder tables/charts/pictures
    and grouped shapes!) from a 4:3/source slide onto a target 16:9 slide with disjoint non-overlapping slots & zero distortion."""
    counts = {"tables": 0, "charts": 0, "pictures": 0, "textboxes": 0}
    has_override_table = isinstance(sl_spec.get("table"), dict)
    has_override_chart = isinstance(sl_spec.get("chart"), dict)
    has_override_img = bool(sl_spec.get("image_rel") or sl_spec.get("pdf_crop"))
    has_override_bullets = bool([str(b).strip() for b in sl_spec.get("bullets", []) if str(b).strip()])

    dst_w, dst_h = max(1, dst_dims[0]), max(1, dst_dims[1])
    src_title_id = src_slide.shapes.title.shape_id if src_slide.shapes.title is not None else None

    media_items: list[tuple[str, Any, tuple[int, int, int, int]]] = []
    textbox_items: list[tuple[Any, tuple[int, int, int, int]]] = []

    for sh_el, rect in _iter_source_shapes_with_rects(src_slide.shapes):
        if src_title_id is not None and sh_el.shape_id == src_title_id:
            continue
        is_media_obj = bool(sh_el.has_table or sh_el.has_chart or is_picture_shape(sh_el))
        if sh_el.is_placeholder and not is_media_obj:
            continue
        if sh_el.has_table and not has_override_table:
            rows = [[c.text.strip() for c in r.cells] for r in sh_el.table.rows]
            if len(rows) >= 2 and rows[0]:
                media_items.append(("table", sh_el, rect))
        elif sh_el.has_chart and not has_override_chart:
            media_items.append(("chart", sh_el, rect))
        elif is_picture_shape(sh_el) and not has_override_img:
            media_items.append(("picture", sh_el, rect))
        elif sh_el.has_text_frame and sh_el.text_frame.text.strip() and not has_override_bullets:
            textbox_items.append((sh_el, rect))

    # Allocate strictly disjoint safe slots for all media objects
    if media_items:
        if has_two_text_cols:
            # Two text columns occupy the upper band (0.215H..0.485H); media goes cleanly into lower band
            region = (int(0.055 * dst_w), int(0.500 * dst_h), int(0.890 * dst_w), int(0.385 * dst_h))
            slots = _allocate_disjoint_slots(media_items, region, dst_dims)
        elif has_left_bullets:
            # Single left text column occupies left half; media tiles cleanly inside right column
            region = (int(0.515 * dst_w), int(0.225 * dst_h), int(0.430 * dst_w), int(0.650 * dst_h))
            slots = _allocate_disjoint_slots(media_items, region, dst_dims)
        elif len(media_items) == 1:
            kind0, _, r0 = media_items[0]
            min_w = 0.65 if kind0 in ("table", "chart") else 0.25
            min_h = 0.50 if kind0 in ("table", "chart") else 0.25
            slots = [remap_rect_safe(r0, src_dims, dst_dims, min_w_frac=min_w, min_h_frac=min_h)]
        else:
            region = (int(0.055 * dst_w), int(0.220 * dst_h), int(0.890 * dst_w), int(0.665 * dst_h))
            slots = _allocate_disjoint_slots(media_items, region, dst_dims)

        for (kind, sh_el, _rect), area in zip(media_items, slots):
            if kind == "table":
                rows = [[c.text.strip() for c in r.cells] for r in sh_el.table.rows]
                cfg = {"headers": rows[0], "rows": rows[1:], "title": sh_el.name}
                if add_native_table(dst_slide, area, input_dir, cfg, accent_rgb=accent_rgb) is not None:
                    counts["tables"] += 1
            elif kind == "chart":
                gf, _ = migrate_native_chart_object(sh_el, dst_slide, area)
                if gf is not None:
                    counts["charts"] += 1
            elif kind == "picture":
                try:
                    crop = {side: float(getattr(sh_el, f"crop_{side}", 0.0)) for side in ("left", "right", "top", "bottom")}
                    if insert_picture_fit_blob(dst_slide, sh_el.image.blob, *area, crop=crop) is not None:
                        counts["pictures"] += 1
                except Exception:
                    pass

    for sh_el, rect in textbox_items:
        area = remap_rect_safe(rect, src_dims, dst_dims, min_w_frac=0.25, min_h_frac=0.12)
        if has_left_bullets and not has_two_text_cols and area[0] < int(0.50 * dst_w):
            area = (int(0.515 * dst_w), max(area[1], int(0.74 * dst_h)), int(0.430 * dst_w), min(area[3], int(0.14 * dst_h)))
        tb = dst_slide.shapes.add_textbox(*area)
        tb.name = f"Migrated | {sh_el.name}"
        tf = tb.text_frame
        tf.word_wrap = True
        lines = [p.text.strip() for p in sh_el.text_frame.paragraphs if p.text.strip()]
        tb_pt = compute_adaptive_body_pt(lines, area[2], area[3], master_pt=16.0, floor_pt=13.0) or 15.0
        for li, ltxt in enumerate(lines):
            p = tf.paragraphs[0] if li == 0 else tf.add_paragraph()
            write_bullet_paragraph(p, ltxt, font_pt=tb_pt)
        counts["textboxes"] += 1
    return counts


def _is_protected_fixfit_shape(sl: Any, sh: Any, slide_h: int) -> bool:
    """Protect titles (idx==0), master footers/dates/slide-numbers, headers, and captions."""
    title_sh = sl.shapes.title
    if title_sh is not None and sh.shape_id == title_sh.shape_id:
        return True
    if sh.is_placeholder:
        ph_idx = sh.placeholder_format.idx
        ph_type = int(sh.placeholder_format.type)
        if ph_idx == 0 or ph_type in (1, 3, 13, 14, 15, 16):
            return True
    nm = (sh.name or "").lower()
    if any(k in nm for k in ("footer", "header", "slide number", "date", "caption", "kpi")):
        return True
    if slide_h > 0 and sh.top is not None and sh.height is not None:
        if sh.top >= int(0.86 * slide_h) or (sh.top + sh.height) <= int(0.17 * slide_h):
            return True
    return False


def _infer_inherited_body_pt(sh: Any, para: Any, prs: Any = None) -> float | None:
    if para.font.size is not None:
        return float(para.font.size.pt)
    try:
        lvl = int(para.level or 0) + 1
        a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        for el in sh._element.iter(f"{a_ns}lvl{lvl}pPr"):
            dr = el.find(f"{a_ns}defRPr")
            if dr is not None and dr.attrib.get("sz"):
                return int(dr.attrib["sz"]) / 100.0
    except Exception:
        pass
    if prs is not None:
        return infer_master_style_pt(prs, "bodyStyle", level=int(para.level or 0) + 1, fallback=None)
    return None


def detect_pdf_body_overflow_pages(pdf_path: pathlib.Path) -> list[int]:
    """Detect ONLY genuine body-zone text overflow (strictly ignoring master header/footer safe bands)."""
    if not pdf_path.is_file():
        return []
    bad_pages: list[int] = []
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
        with fitz.open(str(pdf_path)) as doc:
            for i, pg in enumerate(doc, 1):
                r = pg.rect
                w, h = float(r.width), float(r.height)
                overflow = False
                clip_arg = fitz.INFINITE_RECT() if hasattr(fitz, "INFINITE_RECT") else None
                blocks = pg.get_text("dict", flags=0, clip=clip_arg).get("blocks", []) if clip_arg is not None else pg.get_text("dict", flags=0).get("blocks", [])
                for blk in blocks:
                    if blk.get("type", 0) != 0:
                        continue
                    bx0, by0, bx1, by1 = blk.get("bbox", (0, 0, 0, 0))
                    if by1 <= 0.16 * h or by0 >= 0.88 * h:
                        continue
                    for ln in blk.get("lines", []):
                        for sp in ln.get("spans", []):
                            if not str(sp.get("text") or "").strip():
                                continue
                            x0, y0, x1, y1 = sp["bbox"]
                            if y1 <= 0.16 * h or y0 >= 0.88 * h:
                                continue
                            if x0 < -4.0 or x1 > w + 4.0 or y1 > h + 2.0 or (y0 < 0.85 * h and y1 > 0.915 * h):
                                overflow = True
                                break
                        if overflow:
                            break
                    if overflow:
                        break
                if overflow:
                    bad_pages.append(i)
    except Exception:
        return []
    return bad_pages


def fixfit_pdf_overflow(pptx_path: pathlib.Path, pdf_path: pathlib.Path, pass_idx: int = 1) -> list[dict[str, Any]]:
    """Bug #1 FIXED: body-only PDF overflow repair.
    - Excludes master header/footer safe bands from overflow detection (stops 3x wasted PDF re-renders!).
    - Strictly skips titles (idx==0), footers, dates, and slide numbers.
    - NEVER overwrites inherited (None) master sizes to 12pt; applies gentle spacing / -10% scaling with >= 13pt floor.
    """
    if not pdf_path.is_file() or not pptx_path.is_file():
        return []
    bad_pages = detect_pdf_body_overflow_pages(pdf_path)
    if not bad_pages:
        return []
    repairs: list[dict[str, Any]] = []
    try:
        from pptx import Presentation
        from pptx.enum.text import MSO_AUTO_SIZE
        from pptx.util import Pt

        prs = Presentation(str(pptx_path))
        slide_h = int(prs.slide_height)
        scale = 0.90 if pass_idx == 1 else 0.88
        floor_pt = 13.0
        for pno in sorted(set(bad_pages)):
            if not (1 <= pno <= len(prs.slides)):
                continue
            sl = prs.slides[pno - 1]
            adjusted = 0
            for sh in sl.shapes:
                if not sh.has_text_frame or not sh.text.strip():
                    continue
                if _is_protected_fixfit_shape(sl, sh, slide_h):
                    continue
                tf = sh.text_frame
                tf.word_wrap = True
                if pass_idx >= 2:
                    try:
                        tf.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
                    except Exception:
                        pass
                for para in tf.paragraphs:
                    if not para.text.strip():
                        continue
                    para.line_spacing = 1.06 if pass_idx == 1 else 1.02
                    para.space_after = Pt(3 if pass_idx == 1 else 2)
                    inh_pt = _infer_inherited_body_pt(sh, para, prs=prs)
                    for run in para.runs:
                        if run.font.size is not None:
                            cur_pt = run.font.size.pt
                            new_pt = max(floor_pt, round(cur_pt * scale, 1))
                            if new_pt < cur_pt - 0.05:
                                run.font.size = Pt(new_pt)
                                adjusted += 1
                        elif inh_pt is not None and inh_pt > floor_pt + 0.5:
                            run.font.size = Pt(max(floor_pt, round(inh_pt * scale, 1)))
                            adjusted += 1
                    if not para.runs and para.font.size is not None:
                        cur_pt = para.font.size.pt
                        new_pt = max(floor_pt, round(cur_pt * scale, 1))
                        if new_pt < cur_pt - 0.05:
                            para.font.size = Pt(new_pt)
                            adjusted += 1
            if adjusted:
                repairs.append({"pass": pass_idx, "slide_number": pno, "runs_adjusted": adjusted, "floor_pt": floor_pt})
        if repairs:
            prs.save(str(pptx_path))
    except Exception:
        return []
    return repairs


def find_soffice() -> str | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    if os.name == "nt":
        for env_k in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_k)
            if not base:
                continue
            for sub in ("Programs/LibreOffice/program/soffice.com", "LibreOffice/program/soffice.com", "LibreOffice/program/soffice.exe"):
                cand = pathlib.Path(base) / sub
                if cand.is_file():
                    return str(cand)
    return None


def render_pdf_to_pngs(pdf_path: pathlib.Path, out_dir: pathlib.Path, prefix: str, dpi: int = 150) -> list[str]:
    for old_png in out_dir.glob(f"{prefix}*.png"):
        old_png.unlink(missing_ok=True)
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        try:
            r2 = subprocess.run(
                [pdftoppm, "-png", "-r", str(dpi), str(pdf_path), str(out_dir / prefix)],
                capture_output=True, text=True, timeout=45,
            )
            if r2.returncode == 0:
                pngs = sorted(x.name for x in out_dir.glob(f"{prefix}*.png"))
                if pngs:
                    return pngs
        except Exception:
            pass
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
                nm = f"{prefix}-{idx:02d}.png"
                pix.save(str(out_dir / nm))
                out_names.append(nm)
        return out_names
    except Exception:
        return []


def render_pptx_previews(pptx_path: pathlib.Path, output_dir: pathlib.Path, skip: bool = False) -> dict[str, Any]:
    if skip:
        return {"pdf_rendered": False, "png_previews": [], "status": "preview_skipped_by_flag"}
    soffice = find_soffice()
    info: dict[str, Any] = {"pdf_rendered": False, "png_previews": [], "status": "renderer_unavailable_local"}
    if not soffice:
        return info
    try:
        with tempfile.TemporaryDirectory() as scratch:
            temp = pathlib.Path(scratch)
            env = dict(os.environ)
            if not env.get("HOME"):
                env["HOME"] = str(temp)
            p = subprocess.run(
                [soffice, "-env:UserInstallation=" + (temp / "profile").as_uri(), "--headless", "--convert-to", "pdf", "--outdir", str(temp), str(pptx_path.resolve())],
                capture_output=True, timeout=75, env=env,
            )
            fresh = temp / (pptx_path.stem + ".pdf")
            if p.returncode or not fresh.is_file() or fresh.stat().st_size <= 100:
                info["status"] = "render_failed"
                return info
            pdf_path = output_dir / fresh.name
            shutil.copyfile(fresh, pdf_path)
        info["pdf_rendered"] = True
        info["pdf_file"] = pdf_path.name
        info["status"] = "pdf_rendered"
        pngs = render_pdf_to_pngs(pdf_path, output_dir, f"{pptx_path.stem}-slide", dpi=150)
        info["png_previews"] = pngs
        if pngs:
            info["status"] = "pdf_and_png_rendered"
    except Exception as exc:
        info["status"] = f"render_error:{type(exc).__name__}"
    return info


def render_deck_contact_sheet(png_paths: list[pathlib.Path], dest: pathlib.Path) -> dict[str, Any] | None:
    if not png_paths:
        return None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageDraw, ImageFont
        resamp = getattr(Image, "Resampling", Image).LANCZOS
        thumbs = []
        for idx, p in enumerate(png_paths[:20], 1):
            if p.is_file():
                with Image.open(p) as raw:
                    im = raw.convert("RGB")
                    im.thumbnail((560, 340), resample=resamp)
                    thumbs.append((f"Slide {idx} ({p.name})", im))
        if not thumbs:
            return None
        cols = 3 if len(thumbs) >= 5 else (2 if len(thumbs) >= 2 else 1)
        rows = math.ceil(len(thumbs) / cols)
        pad, hdr = 14, 24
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


def audit_template_fidelity(
    pptx_path: pathlib.Path,
    template_path: pathlib.Path | None = None,
    source_path: pathlib.Path | None = None,
    pdf_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Independently inspect output .pptx for XML master/theme preservation, aspect-ratio adaptation,
    title hierarchy preservation, bounds safety, export font consistency, notes preservation, and zero image distortion."""
    report: dict[str, Any] = {
        "pptx_file": pptx_path.name,
        "master_preserved": True,
        "master_theme_xml_unchanged": True,
        "title_hierarchy_preserved": True,
        "slide_count": 0,
        "notes_slide_count": 0,
        "layouts_used": [],
        "distorted_images": [],
        "out_of_bounds_shapes": [],
        "overlapping_pairs": [],
        "images_checked": 0,
        "tables_count": 0,
        "charts_count": 0,
        "zero_image_distortion": True,
        "pptx_declared_fonts": [],
        "pdf_fonts_rendered": [],
        "pdf_page_count_matches": None,
    }
    try:
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        from PIL import Image

        prs = Presentation(str(pptx_path))
        W, H = int(prs.slide_width), int(prs.slide_height)
        report["slide_count"] = len(prs.slides)
        report["width_in"] = round(W / 914400.0, 2)
        report["height_in"] = round(H / 914400.0, 2)

        if source_path and source_path.is_file():
            src_p = Presentation(str(source_path))
            sw_in, sh_in = round(src_p.slide_width / 914400.0, 2), round(src_p.slide_height / 914400.0, 2)
            report["source_dimensions_in"] = [sw_in, sh_in]
            report["aspect_ratio_adapted"] = f"{sw_in}x{sh_in} in -> {report['width_in']}x{report['height_in']} in"

        if template_path and template_path.is_file():
            tpl = Presentation(str(template_path))
            tpl_layouts = {lay.name for lay in tpl.slide_layouts}
            report["template_dimensions_match"] = (
                abs(W - tpl.slide_width) < 5000 and abs(H - tpl.slide_height) < 5000
            )
            with zipfile.ZipFile(pptx_path) as now_z, zipfile.ZipFile(template_path) as tpl_z:
                parts = [k for k in tpl_z.namelist() if k.startswith(("ppt/slideMasters/", "ppt/theme/", "ppt/slideLayouts/")) and k.endswith(".xml")]
                def _canon(k: str, z: zipfile.ZipFile) -> str:
                    return ET.canonicalize(z.read(k).decode("utf-8"), strip_text=True)
                changed = [k for k in parts if k not in now_z.namelist() or _canon(k, now_z) != _canon(k, tpl_z)]
                report["template_parts_checked"] = len(parts)
                report["template_parts_changed"] = changed
                if changed:
                    report["master_theme_xml_unchanged"] = False
                    report["master_preserved"] = False
        else:
            tpl_layouts = None

        declared_fonts: set[str] = set()
        for idx, sl in enumerate(prs.slides, 1):
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame and sl.notes_slide.notes_text_frame.text.strip():
                report["notes_slide_count"] += 1
            lname = sl.slide_layout.name if sl.slide_layout else ""
            report["layouts_used"].append({"slide": idx, "layout": lname})
            if tpl_layouts is not None and lname and lname not in tpl_layouts:
                report["master_preserved"] = False
            # Verify title placeholder was NOT flattened to <= 14pt!
            if sl.shapes.title is not None and sl.shapes.title.has_text_frame:
                for p in sl.shapes.title.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            declared_fonts.add(str(r.font.name))
                        if r.font.size is not None and r.font.size.pt <= 14.5:
                            report["title_hierarchy_preserved"] = False
            for sh in sl.shapes:
                if sh.has_text_frame:
                    for p in sh.text_frame.paragraphs:
                        for r in p.runs:
                            if r.font.name:
                                declared_fonts.add(str(r.font.name))
                if sh.has_table:
                    report["tables_count"] += 1
                if sh.has_chart:
                    report["charts_count"] += 1
                if sh.left is not None and sh.top is not None and sh.width is not None and sh.height is not None:
                    has_content = sh.has_table or sh.has_chart or is_picture_shape(sh) or (sh.has_text_frame and sh.text.strip())
                    if has_content and (sh.left < -50000 or sh.top < -50000 or sh.left + sh.width > W + 50000 or sh.top + sh.height > H + 50000):
                        report["out_of_bounds_shapes"].append({"slide": idx, "shape": sh.name})
                if is_picture_shape(sh) and sh.width > 0 and sh.height > 0:
                    try:
                        with Image.open(io.BytesIO(sh.image.blob)) as im:
                            nat_ar = im.width / max(1.0, float(im.height))
                        c_l = float(getattr(sh, "crop_left", 0.0) or 0.0)
                        c_r = float(getattr(sh, "crop_right", 0.0) or 0.0)
                        c_t = float(getattr(sh, "crop_top", 0.0) or 0.0)
                        c_b = float(getattr(sh, "crop_bottom", 0.0) or 0.0)
                        eff_ar = nat_ar * max(0.05, 1.0 - c_l - c_r) / max(0.05, 1.0 - c_t - c_b)
                        ren_ar = sh.width / max(1.0, float(sh.height))
                        rel_err = abs(ren_ar - eff_ar) / max(0.001, eff_ar)
                        report["images_checked"] += 1
                        if rel_err > 0.03:
                            report["distorted_images"].append({"slide": idx, "shape": sh.name, "aspect_error_pct": round(rel_err * 100, 2)})
                            report["zero_image_distortion"] = False
                    except Exception:
                        pass
            # Detect pairwise visual overlap among active content shapes (tables, charts, pictures, non-empty textboxes)
            active_boxes: list[tuple[str, int, int, int, int]] = []
            for sh in sl.shapes:
                is_act = sh.has_table or sh.has_chart or is_picture_shape(sh) or (sh.has_text_frame and sh.text.strip())
                if is_act and sh.left is not None and sh.top is not None and sh.width and sh.height:
                    active_boxes.append((sh.name, int(sh.left), int(sh.top), int(sh.width), int(sh.height)))
            for i_a, (na, ax, ay, aw, ah) in enumerate(active_boxes):
                for nb, bx, by, bw, bh in active_boxes[:i_a]:
                    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
                    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
                    if ix * iy > 0.05 * max(1, min(aw * ah, bw * bh)):
                        report["overlapping_pairs"].append({"slide": idx, "shapes": [nb, na]})
        report["pptx_declared_fonts"] = sorted(declared_fonts)
        if pdf_path and pdf_path.is_file():
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    try:
                        import pymupdf as fitz  # type: ignore
                    except ImportError:
                        import fitz  # type: ignore
                with fitz.open(str(pdf_path)) as pdoc:
                    report["pdf_page_count_matches"] = (len(pdoc) == len(prs.slides))
                    pfonts: set[str] = set()
                    for pg in pdoc:
                        for fnt in pg.get_fonts():
                            if len(fnt) > 3 and fnt[3]:
                                pfonts.add(str(fnt[3]))
                    report["pdf_fonts_rendered"] = sorted(pfonts)
            except Exception:
                pass
    except Exception as exc:
        report["audit_note"] = f"partial_audit:{type(exc).__name__}"
    return report


_QTY_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*"
    r"((?:%|‰|°C|°F|µg|μg|mg|kg|km|mL|μL|µL|[fpnuμµmkMGT]?(?:W|V|A|Pa|J|Hz|Ω|mol|M)|"
    r"mV|kPa|MPa|ms|min|nm|mm|cm|GHz|MHz|kHz|Hz|mA|mol|ppm|mmol|mM|μM|µM|g|h|s|L|V|K|C|m|W|Pa|d|years?|stations?)"
    r"(?:/(?:[μµumk]?g|[μµum]?L|m[lL]|mol|m[²³]?|s|min|d|h|yr|km[²³]?))?)?(?![A-Za-z0-9_])"
)
_PM_QTY_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(?:±|\+/-)\s*"
    r"([+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*"
    r"((?:%|‰|°C|°F|µg|μg|mg|kg|km|mL|μL|µL|[fpnuμµmkMGT]?(?:W|V|A|Pa|J|Hz|Ω|mol|M)|"
    r"mV|kPa|MPa|ms|min|nm|mm|cm|GHz|MHz|kHz|Hz|mA|mol|ppm|mmol|mM|μM|µM|g|h|s|L|V|K|C|m|W|Pa|d|years?|stations?)"
    r"(?:/(?:[μµumk]?g|[μµum]?L|m[lL]|mol|m[²³]?|s|min|d|h|yr|km[²³]?))?)(?![A-Za-z0-9_])"
)
_STRUCT_REF_RE = re.compile(
    r"(?:"
    r"^\s*\d+(?:\.\d+)*\.\s+"
    r"|\b(?:16:9|4:3|16:10)\b"
    r"|\b(?:fig(?:ure)?s?\.?|tab(?:le)?s?\.?|eq(?:uation)?s?\.?|sec(?:tion)?s?\.?|slide|slides|page|pages|step|steps|phase|phases|stage|stages|part|parts|run|group|panel|q)\s*#?\(?[A-Za-z]?\d+(?:\.\d+)*[a-z]?\)?\b"
    r"|\[(?:\d+(?:\s*[-–,]\s*\d+)*)\]"
    r"|(?:图|表|式|公式|第)\s*\d+(?:\.\d+)*\s*[页步节条题点组阶段]?"
    r")",
    re.I | re.M,
)
_STAGING_NOTE_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:seconds?|secs?|minutes?|mins?)\b|\d+\s*(?:秒|分钟))",
    re.I,
)
_HDR_UNIT_RULES = [
    (re.compile(r"\((%|‰|°C|°F|µg|μg|mg|kg|km|mL|μL|µL|mV|kPa|MPa|ms|min|nm|mm|cm|GHz|MHz|kHz|Hz|mA|mol|ppm|mmol|mM|μM|µM|g|h|s|L|V|K|W|Pa|d)(?:\s+cm[-−]2|/[A-Za-z0-9²³μµ]+)?\)", re.I), 1),
    (re.compile(r"(?:^|_)pct(?:$|_)", re.I), "%"),
    (re.compile(r"(?:^|_)mA(?:$|_)", re.I), "mA"),
    (re.compile(r"(?:^|_)mV(?:$|_)", re.I), "mV"),
    (re.compile(r"(?:^|_)V(?:$|_)"), "V"),
    (re.compile(r"(?:^|_)nm(?:$|_)", re.I), "nm"),
    (re.compile(r"(?:^|_)mg(?:$|_)", re.I), "mg"),
    (re.compile(r"(?:^|_)mL(?:$|_)", re.I), "mL"),
    (re.compile(r"(?:^|_)h(?:$|_)", re.I), "h"),
]


def _norm_unit(u: str) -> str:
    u = str(u or "").replace("µ", "μ").strip()
    return "C" if u == "°C" else u


def extract_quantities_strict(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in str(text or "").splitlines():
        val = re.sub(r"\s+", " ", line.replace("−", "-")).strip()
        pm_units: dict[str, str] = {}
        for pm in _PM_QTY_RE.finditer(val):
            n1 = pm.group(1).replace(",", "")
            u_shared = _norm_unit(pm.group(3))
            if u_shared:
                pm_units[n1] = u_shared
        for n, u in _QTY_NUM_RE.findall(val):
            nc = n.replace(",", "")
            uc = _norm_unit(u)
            if not uc and nc in pm_units:
                uc = pm_units[nc]
            out.append((nc, uc))
    return out


def _unit_from_hdr(hdr: str) -> str:
    for pat, repl in _HDR_UNIT_RULES:
        m = pat.search(hdr)
        if m:
            return _norm_unit(m.group(repl) if isinstance(repl, int) else repl)
    return ""


def _resolve_col_units(hdrs: list[str]) -> list[str]:
    col_u = [_unit_from_hdr(h) for h in hdrs]
    for ci, h in enumerate(hdrs):
        if not col_u[ci] and ci > 0 and col_u[ci - 1] and re.search(r"(?:^|[_\s\-])(?:sd|std|se|sem|err|error|ci)$", h.strip(), re.I):
            col_u[ci] = col_u[ci - 1]
    return col_u


def build_source_quantity_index(source_texts: dict[str, str]) -> tuple[set[str], set[tuple[str, str]]]:
    nums: set[str] = set()
    num_units: set[tuple[str, str]] = set()
    for rel, txt in source_texts.items():
        for n, u in extract_quantities_strict(txt):
            nums.add(n)
            num_units.add((n, u))
        for m in re.finditer(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)(h|hr|hrs|min|s|ms|nm|mm|cm|mA|mV|V|C)\b", txt):
            nu = "h" if m.group(2) in ("h", "hr", "hrs") else _norm_unit(m.group(2))
            nums.add(m.group(1))
            num_units.add((m.group(1), nu))
        lines = txt.splitlines()
        if rel.lower().endswith((".csv", ".tsv")) and len(lines) >= 2:
            delim = "\t" if rel.lower().endswith(".tsv") else ","
            try:
                hdrs = next(csv.reader([lines[0]], delimiter=delim))
                col_u = _resolve_col_units(hdrs)
                for ln in lines[1:]:
                    if not ln.strip():
                        continue
                    cells = next(csv.reader([ln], delimiter=delim))
                    for ci, cell in enumerate(cells):
                        if ci < len(col_u) and col_u[ci]:
                            for n, u in extract_quantities_strict(cell):
                                nums.add(n)
                                if not u:
                                    num_units.add((n, col_u[ci]))
            except Exception:
                pass
        for li, ln in enumerate(lines):
            s = ln.strip()
            if s.startswith("|") and s.count("|") >= 2 and li + 1 < len(lines) and re.fullmatch(r"[\|\s:\-]+", lines[li + 1].strip()):
                hdrs = [c.strip() for c in s.strip("|").split("|")]
                col_u = _resolve_col_units(hdrs)
                rj = li + 2
                while rj < len(lines) and lines[rj].strip().startswith("|"):
                    cells = [c.strip() for c in lines[rj].strip().strip("|").split("|")]
                    for ci, cell in enumerate(cells):
                        if ci < len(col_u) and col_u[ci]:
                            for n, u in extract_quantities_strict(cell):
                                nums.add(n)
                                if not u:
                                    num_units.add((n, col_u[ci]))
                    rj += 1
            elif " | " in s and not s.startswith("|"):
                hdrs = [c.strip() for c in s.split(" | ")]
                col_u = _resolve_col_units(hdrs)
                if any(col_u):
                    rj = li + 1
                    while rj < len(lines) and " | " in lines[rj]:
                        cells = [c.strip() for c in lines[rj].strip().split(" | ")]
                        if len(cells) != len(hdrs):
                            break
                        for ci, cell in enumerate(cells):
                            if col_u[ci]:
                                for n, u in extract_quantities_strict(cell):
                                    nums.add(n)
                                    if not u:
                                        num_units.add((n, col_u[ci]))
                        rj += 1
            elif ":" in s:
                lbl, rhs = s.split(":", 1)
                rhs_s = rhs.strip()
                u_ser = _unit_from_hdr(lbl)
                if u_ser and rhs_s and re.fullmatch(r"[\d\.\-,\s]+", rhs_s):
                    for n, u in extract_quantities_strict(rhs_s):
                        nums.add(n)
                        if not u:
                            num_units.add((n, u_ser))
    return nums, num_units


def check_slide_visible_metrics(
    sl: dict[str, Any],
    source_nums: set[str],
    source_num_units: set[tuple[str, str]],
) -> list[str]:
    if not source_nums:
        return []
    chunks: list[str] = []
    if sl.get("title"):
        chunks.append(_STRUCT_REF_RE.sub(" ", strip_md_bold(sl["title"])))
    for b in sl.get("bullets", []) or []:
        chunks.append(_STRUCT_REF_RE.sub(" ", strip_md_bold(b)))
    if isinstance(sl.get("table"), dict) and not sl["table"].get("source_rel"):
        for h in sl["table"].get("headers", []) or []:
            chunks.append(strip_md_bold(h))
        for row in sl["table"].get("rows", []) or []:
            if isinstance(row, list):
                chunks.extend(strip_md_bold(c) for c in row)
    notes_s = format_speaker_notes(sl.get("speaker_notes", ""))
    if notes_s:
        chunks.append(_STRUCT_REF_RE.sub(" ", _STAGING_NOTE_RE.sub(" ", strip_md_bold(notes_s))))
    for vm in sl.get("verified_metrics", []) or []:
        chunks.append(strip_md_bold(vm))

    bad: list[str] = []
    seen_q: set[tuple[str, str]] = set()
    for n, u in extract_quantities_strict("\n".join(chunks)):
        if re.match(r"^(?:19|20)\d{2}$", n):
            continue
        if (n, u) in seen_q:
            continue
        seen_q.add((n, u))
        if n not in source_nums:
            bad.append(f"{n}{u}")
        elif u and (n, u) not in source_num_units:
            bad.append(f"{n}{u}")
    return bad
