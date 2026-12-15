#!/usr/bin/env python3
"""Non-blocking academic slide-editing helpers (v3.1.0):
- Output contract .pptx filename resolution
- Structured speaker_notes formatting & bold lead-in bullet writer (master-font preserving)
- Normalized proportional native editable tables (Bug #3 fixed) + in-place table/chart updating
- Cryptographic per-slide XML/media snapshot for untouched-slide preservation proof
- Title/footer/master-safe PDF overflow fixfit (Bug #1 fixed: floor >= 13pt, never flattens None sizes)
- Cross-platform LibreOffice + PyMuPDF PNG preview rendering, deck contact sheet, and before/after visual diff strip
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import contextlib
import csv
import hashlib
import io
import math
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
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
    """Read target master theme accent1 RGB (read-only) so edited tables harmonize with the deck palette."""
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
    """Write bullet text with inline **bold** support and automatic bold lead-in ('Key: value') while inheriting master font."""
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


def patch_paragraph_text(para: Any, find_str: str, repl_str: str) -> int:
    """Replace `find_str` -> `repl_str` inside a paragraph even when split across multiple OOXML runs."""
    if not find_str or find_str not in para.text:
        return 0
    hits = 0
    for run in para.runs:
        if find_str in run.text:
            run.text = run.text.replace(find_str, repl_str)
            hits += 1
    if hits:
        return hits
    full = para.text
    runs = list(para.runs)
    if not runs or "".join(r.text for r in runs) != full:
        para.text = full.replace(find_str, repl_str)
        return 1
    while find_str in "".join(r.text for r in runs):
        cur_full = "".join(r.text for r in runs)
        begin = cur_full.index(find_str)
        end = begin + len(find_str)
        off = 0
        for r in runs:
            t = r.text
            until = off + len(t)
            if off < end and until > begin:
                r.text = t[: max(0, begin - off)] + (repl_str if off <= begin < until else "") + t[max(0, end - off) :]
            off = until
        hits += 1
        if hits >= 20:
            break
    return hits


def _maybe_convert_svg_path(img_path: pathlib.Path, work_dir: pathlib.Path | None = None) -> pathlib.Path | None:
    if img_path.suffix.lower() != ".svg":
        return img_path
    blob = img_path.read_bytes()
    out_dir = work_dir or img_path.parent
    out_png = out_dir / f"{img_path.stem}_rasterized.png"
    try:
        import cairosvg  # type: ignore
        out_png.write_bytes(cairosvg.svg2png(bytestring=blob, scale=2.0))
        return out_png
    except Exception:
        pass
    for cmd_name in ("rsvg-convert", "inkscape"):
        exe = shutil.which(cmd_name)
        if exe:
            try:
                if cmd_name == "rsvg-convert":
                    r = subprocess.run([exe, "-d", "180", "-p", "180", "-o", str(out_png), str(img_path)], capture_output=True, timeout=25)
                else:
                    r = subprocess.run([exe, str(img_path), "--export-type=png", f"--export-filename={out_png}"], capture_output=True, timeout=25)
                if r.returncode == 0 and out_png.is_file():
                    return out_png
            except Exception:
                pass
    return None


def insert_picture_fit(slide: Any, img_path: pathlib.Path, left: int, top: int, max_w: int, max_h: int, work_dir: pathlib.Path | None = None) -> Any:
    """Insert picture strictly aspect-ratio-locked inside [left, top, max_w, max_h] without distortion."""
    use_p = _maybe_convert_svg_path(img_path, work_dir=work_dir)
    if use_p is None or not use_p.is_file():
        return None
    iw, ih = 1600, 1000
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
        with Image.open(use_p) as im:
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
    return slide.shapes.add_picture(str(use_p), dx, dy, width=w)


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


def update_or_add_picture(
    slide: Any,
    img_path: pathlib.Path,
    area: tuple[int, int, int, int],
    slide_w: int,
    slide_h: int,
    cfg: dict[str, Any] | None = None,
    work_dir: pathlib.Path | None = None,
) -> tuple[Any, str]:
    """In edit_existing mode, cleanly replace an existing content picture in-place to avoid double-image overlap."""
    cfg = cfg or {}
    existing_pics = [
        sh for sh in slide.shapes
        if is_picture_shape(sh) and (sh.width or 0) > int(0.14 * slide_w) and (sh.height or 0) > int(0.14 * slide_h)
    ]
    target_old = None
    if cfg.get("shape_id") is not None:
        target_old = next((sh for sh in existing_pics if sh.shape_id == int(cfg["shape_id"])), None)
    elif len(existing_pics) == 1 and not cfg.get("keep_existing_image"):
        target_old = existing_pics[0]
    use_area = area
    action = "added_picture"
    if target_old is not None:
        ox = max(int(0.05 * slide_w), int(target_old.left or area[0]))
        oy = max(int(0.20 * slide_h), int(target_old.top or area[1]))
        ow = min(max(int(target_old.width or area[2]), int(0.30 * slide_w)), slide_w - ox - int(0.05 * slide_w))
        oh = min(max(int(target_old.height or area[3]), int(0.30 * slide_h)), int(0.89 * slide_h) - oy)
        use_area = (ox, oy, max(1, ow), max(1, oh))
        parent = target_old._element.getparent()
        if parent is not None:
            parent.remove(target_old._element)
        action = "replaced_existing_picture"
    pic = insert_picture_fit(slide, img_path, *use_area, work_dir=work_dir)
    return pic, action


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


def _load_table_spec(input_dir: pathlib.Path, cfg: dict[str, Any]) -> tuple[list[str], list[list[str]]]:
    if cfg.get("source_rel"):
        fp = (input_dir / str(cfg["source_rel"])).resolve()
        if not fp.is_file():
            return [], []
        with fp.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, delimiter="\t" if fp.suffix.lower() == ".tsv" else ",")
            cols = cfg.get("columns") or list(reader.fieldnames or [])
            raw_rows = list(reader)[: int(cfg.get("max_rows", 8))]
            headers = [str(c) for c in cols]
            rows = [[str(r.get(c, "")).strip() for c in cols] for r in raw_rows]
        return headers, rows
    headers = [str(h) for h in cfg.get("headers", [])]
    rows = [[str(c) for c in row] for row in cfg.get("rows", [])]
    return headers, rows


def add_native_table(
    slide: Any,
    area: tuple[int, int, int, int],
    input_dir: pathlib.Path,
    cfg: dict[str, Any],
    accent_rgb: tuple[int, int, int] = (0x1E, 0x3A, 0x5F),
) -> Any:
    """Add a clean, proportionally sized native editable PPTX table (Bug #3 fixed)."""
    try:
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
        from pptx.util import Pt
    except ImportError:
        return None

    headers, rows = _load_table_spec(input_dir, cfg)
    if not headers or not rows:
        return None
    ncols = len(headers)
    norm_rows = [(r + [""] * max(0, ncols - len(r)))[:ncols] for r in rows]
    nrows = len(norm_rows) + 1
    x, y, w, h = area
    row_h = min(h, int(max(1, nrows) * 400000))
    gf = slide.shapes.add_table(nrows, ncols, x, y, w, row_h)
    gf.name = "Table | " + str(cfg.get("source_rel") or cfg.get("title") or "updated")
    tbl = gf.table
    col_lens = [max(4, min(32, max([cjk_weighted_len(headers[ci])] + [cjk_weighted_len(r[ci]) for r in norm_rows]))) for ci in range(ncols)]
    widths = compute_proportional_col_widths(col_lens, w, min_frac=0.08)
    for ci, cw in enumerate(widths):
        tbl.columns[ci].width = cw
    per_row_h = max(180000, row_h // max(1, nrows))
    for ri in range(nrows):
        tbl.rows[ri].height = per_row_h
    body_pt = 9.5 if (ncols >= 6 or nrows >= 8) else (11.0 if (ncols >= 5 or nrows >= 7) else 12.0)
    ar, ag, ab = accent_rgb
    for ci, htxt in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = Pt(5)
        cell.margin_right = Pt(5)
        cell.margin_top = Pt(3)
        cell.margin_bottom = Pt(3)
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
            cell.margin_left = Pt(5)
            cell.margin_right = Pt(5)
            cell.margin_top = Pt(3)
            cell.margin_bottom = Pt(3)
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


def update_or_add_table(
    slide: Any,
    area: tuple[int, int, int, int],
    input_dir: pathlib.Path,
    cfg: dict[str, Any],
    slide_w: int,
    slide_h: int,
    accent_rgb: tuple[int, int, int] = (0x1E, 0x3A, 0x5F),
) -> tuple[Any, str]:
    """In edit_existing mode, cleanly replace an existing slide table in-place (zero double-table overlap)."""
    existing_tables = [sh for sh in slide.shapes if sh.has_table]
    target_old = None
    if cfg.get("shape_id") is not None:
        target_old = next((sh for sh in existing_tables if sh.shape_id == int(cfg["shape_id"])), None)
    elif len(existing_tables) == 1 and not cfg.get("keep_existing_table"):
        target_old = existing_tables[0]

    use_area = area
    action = "added_native_table"
    if target_old is not None:
        old_x = max(int(0.05 * slide_w), int(target_old.left or area[0]))
        old_y = max(int(0.21 * slide_h), int(target_old.top or area[1]))
        old_w = max(int(target_old.width or area[2]), int(0.84 * slide_w))
        old_w = min(old_w, slide_w - old_x - int(0.05 * slide_w))
        old_h = min(max(int(target_old.height or area[3]), int(0.45 * slide_h)), int(0.89 * slide_h) - old_y)
        use_area = (old_x, old_y, max(1, old_w), max(1, old_h))
        parent = target_old._element.getparent()
        if parent is not None:
            parent.remove(target_old._element)
        action = "replaced_existing_table"

    gf = add_native_table(slide, use_area, input_dir, cfg, accent_rgb=accent_rgb)
    return gf, action


def _load_chart_data(input_dir: pathlib.Path, cfg: dict[str, Any]) -> tuple[list[str], dict[str, list[float]]]:
    cats: list[str] = []
    series_map: dict[str, list[float]] = {}
    if cfg.get("source_rel"):
        fp = (input_dir / str(cfg["source_rel"])).resolve()
        if not fp.is_file():
            return [], {}
        with fp.open(encoding="utf-8-sig", newline="") as fh:
            reader = list(csv.DictReader(fh, delimiter="\t" if fp.suffix.lower() == ".tsv" else ","))
        if not reader:
            return [], {}
        cat_col = str(cfg.get("category_col") or cfg.get("category") or list(reader[0].keys())[0])
        val_cols = list(cfg.get("value_cols") or cfg.get("series") or [k for k in reader[0].keys() if k != cat_col][:3])
        cats = [str(r.get(cat_col, "")) for r in reader[:12]]
        for vc in val_cols:
            vals = []
            for r in reader[:12]:
                try:
                    raw_v = str(r.get(vc, 0) or 0).strip().replace(",", "")
                    vals.append(float(raw_v))
                except Exception:
                    vals.append(0.0)
            series_map[vc] = vals
    else:
        cats = [str(c) for c in cfg.get("categories", [])]
        for s in cfg.get("series", []):
            if isinstance(s, dict) and s.get("name"):
                series_map[str(s["name"])] = [float(str(v).strip().replace(",", "")) for v in s.get("values", [])]
    return cats, series_map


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
    """Add or update in-place a native editable python-pptx chart with theme colors and data labels."""
    try:
        from pptx.chart.data import CategoryChartData
        from pptx.dml.color import RGBColor
        from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
        from pptx.util import Pt
    except ImportError:
        return None

    cats, series_map = _load_chart_data(input_dir, cfg)
    if not cats or not series_map:
        return None
    cd = CategoryChartData()
    cd.categories = cats
    for sn, sv in series_map.items():
        cd.add_series(sn, sv[: len(cats)])

    # Support lossless in-place data update when editing an existing chart slide
    existing_charts = [sh for sh in slide.shapes if sh.has_chart]
    target_chart = None
    if cfg.get("shape_id") is not None:
        target_chart = next((sh for sh in existing_charts if sh.shape_id == int(cfg["shape_id"])), None)
    elif len(existing_charts) == 1 and cfg.get("in_place", True):
        target_chart = existing_charts[0]
    if target_chart is not None:
        target_chart.chart.replace_data(cd)
        if cfg.get("title"):
            target_chart.chart.has_title = True
            target_chart.chart.chart_title.text_frame.text = strip_md_bold(str(cfg["title"]))
        return target_chart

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


def snapshot_slide(slide: Any) -> str:
    """Compute a deterministic SHA-256 fingerprint of a slide's XML, notes, charts, and images."""
    tokens = [slide._element.xml]
    if slide.has_notes_slide and slide.notes_slide is not None:
        tokens.append(slide.notes_slide._element.xml)
    for sh in slide.shapes:
        try:
            if sh.has_chart:
                cats = [str(c.label) for c in sh.chart.plots[0].categories]
                sers = [(s.name, list(s.values)) for s in sh.chart.series]
                tokens.append(repr((cats, sers)))
            elif is_picture_shape(sh):
                tokens.append(hashlib.sha256(sh.image.blob).hexdigest())
        except Exception:
            pass
    return hashlib.sha256("\n".join(tokens).encode("utf-8", errors="replace")).hexdigest()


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
    """Inspect paragraph, placeholder XML, or slide-master body font size (returns None if unknown)."""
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
    """Detect ONLY genuine body-zone text overflow (strictly ignoring header/footer/master edge bands)."""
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
                    # Skip header/title band and footer/page-number band completely
                    if by1 <= 0.16 * h or by0 >= 0.88 * h:
                        continue
                    for ln in blk.get("lines", []):
                        for sp in ln.get("spans", []):
                            if not str(sp.get("text") or "").strip():
                                continue
                            x0, y0, x1, y1 = sp["bbox"]
                            if y1 <= 0.16 * h or y0 >= 0.88 * h:
                                continue
                            # True horizontal clip, page bottom clip, or body text spilling into footer band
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


def fixfit_pdf_overflow(
    pptx_path: pathlib.Path,
    pdf_path: pathlib.Path,
    pass_idx: int = 1,
    allowed_slides: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Bug #1 FIXED: non-blocking body-only PDF overflow repair.
    - Excludes master header/footer safe bands from overflow detection.
    - Strictly skips titles (idx==0), footers, dates, and slide numbers.
    - NEVER overwrites inherited (None) font sizes to 12pt; applies gentle spacing / -10% scaling with >= 13pt floor.
    - Optionally restricts edits to `allowed_slides` (so untouched slides in edit_existing remain 100% untouched!).
    """
    if not pdf_path.is_file() or not pptx_path.is_file():
        return []
    bad_pages = detect_pdf_body_overflow_pages(pdf_path)
    if allowed_slides is not None:
        bad_pages = [p for p in bad_pages if p in allowed_slides]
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


def render_pptx_previews(pptx_path: pathlib.Path, output_dir: pathlib.Path, skip: bool = False, dpi: int = 150, timeout_sec: int = 75) -> dict[str, Any]:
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
                capture_output=True, timeout=timeout_sec, env=env,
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
        pngs = render_pdf_to_pngs(pdf_path, output_dir, f"{pptx_path.stem}-slide", dpi=dpi)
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


def render_before_after_diff(
    before_pngs: list[pathlib.Path],
    after_pngs: list[pathlib.Path],
    edited_slides: set[int],
    dest: pathlib.Path,
) -> dict[str, Any] | None:
    """Stitch a side-by-side BEFORE | AFTER visual diff audit sheet with per-slide status & pixel-delta badge."""
    if not after_pngs:
        return None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageChops, ImageDraw, ImageFont
        resamp = getattr(Image, "Resampling", Image).LANCZOS
        n_rows = max(len(before_pngs), len(after_pngs))
        tw, th = 520, 300
        pad, hdr = 14, 26
        canvas_w = 2 * tw + 3 * pad
        canvas_h = n_rows * (th + hdr + pad) + pad + 30
        sheet = Image.new("RGB", (canvas_w, canvas_h), (244, 246, 250))
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()
        draw.text((pad, 8), "BEFORE (Starting Deck Backup)", fill=(30, 58, 95), font=font)
        draw.text((2 * pad + tw, 8), "AFTER (Edited Academic Deck)", fill=(15, 118, 110), font=font)

        row_stats: list[dict[str, Any]] = []
        for idx in range(1, n_rows + 1):
            y_row = 30 + pad + (idx - 1) * (th + hdr + pad)
            b_im = None
            a_im = None
            if idx <= len(before_pngs) and before_pngs[idx - 1].is_file():
                with Image.open(before_pngs[idx - 1]) as raw:
                    b_im = raw.convert("RGB")
                    b_im.thumbnail((tw, th), resample=resamp)
            if idx <= len(after_pngs) and after_pngs[idx - 1].is_file():
                with Image.open(after_pngs[idx - 1]) as raw:
                    a_im = raw.convert("RGB")
                    a_im.thumbnail((tw, th), resample=resamp)

            if b_im is None and a_im is not None:
                status = "ADDED"
                badge_rgb = (15, 118, 110)
                diff_pct = 100.0
            elif b_im is not None and a_im is not None:
                b_cmp = b_im.resize(a_im.size) if b_im.size != a_im.size else b_im
                diff_im = ImageChops.difference(b_cmp, a_im).convert("L")
                hist = diff_im.histogram()
                changed_px = sum(hist[12:])
                total_px = max(1, sum(hist))
                diff_pct = round(changed_px * 100.0 / total_px, 2)
                if idx in edited_slides:
                    status = f"EDITED (pixel_diff={diff_pct}%)"
                    badge_rgb = (29, 78, 216)
                else:
                    status = f"UNCHANGED (pixel_diff={diff_pct}%)"
                    badge_rgb = (71, 85, 105)
            else:
                status = "REMOVED"
                badge_rgb = (185, 28, 28)
                diff_pct = 100.0

            draw.text((pad, y_row + 4), f"Slide {idx} | {status}", fill=badge_rgb, font=font)
            y_img = y_row + hdr
            if b_im is not None:
                sheet.paste(b_im, (pad, y_img))
                draw.rectangle([pad, y_img, pad + b_im.width - 1, y_img + b_im.height - 1], outline=(148, 163, 184), width=1)
            else:
                draw.rectangle([pad, y_img, pad + tw - 1, y_img + th - 1], fill=(226, 232, 240), outline=(148, 163, 184), width=1)
                draw.text((pad + 180, y_img + th // 2 - 6), "[NEW SLIDE ADDED]", fill=(71, 85, 105), font=font)
            x_right = 2 * pad + tw
            if a_im is not None:
                sheet.paste(a_im, (x_right, y_img))
                draw.rectangle([x_right, y_img, x_right + a_im.width - 1, y_img + a_im.height - 1], outline=badge_rgb, width=2)
            row_stats.append({"slide": idx, "status": status, "pixel_diff_pct": diff_pct})

        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(dest)
        return {"before_after_diff": dest.name, "rows": len(row_stats), "size": list(sheet.size), "slides": row_stats}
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
        "out_of_bounds_shapes": [],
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
        if template_path and template_path.is_file():
            tpl = Presentation(str(template_path))
            tpl_layouts = {lay.name for lay in tpl.slide_layouts}
            report["template_dimensions_match"] = (
                abs(W - tpl.slide_width) < 5000 and abs(H - tpl.slide_height) < 5000
            )
        else:
            tpl_layouts = None
        for idx, sl in enumerate(prs.slides, 1):
            lname = sl.slide_layout.name if sl.slide_layout else ""
            report["layouts_used"].append({"slide": idx, "layout": lname})
            if tpl_layouts is not None and lname and lname not in tpl_layouts:
                report["master_preserved"] = False
            for sh in sl.shapes:
                if sh.left is not None and sh.top is not None and sh.width is not None and sh.height is not None:
                    has_content = sh.has_table or sh.has_chart or sh.shape_type == MSO_SHAPE_TYPE.PICTURE or (sh.has_text_frame and sh.text.strip())
                    if has_content and (sh.left < -50000 or sh.top < -50000 or sh.left + sh.width > W + 50000 or sh.top + sh.height > H + 50000):
                        report["out_of_bounds_shapes"].append({"slide": idx, "shape": sh.name})
                if is_picture_shape(sh) and sh.width > 0 and sh.height > 0:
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
    """Extract (number, unit) pairs preserving +/- shared units without loose paragraph-wide unit guessing."""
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
    """Build exact (num) and (num, unit) index from all /input/ sources including CSV/Markdown/PPTX table headers & chart series."""
    nums: set[str] = set()
    num_units: set[tuple[str, str]] = set()
    for rel, txt in source_texts.items():
        for n, u in extract_quantities_strict(txt):
            nums.add(n)
            num_units.add((n, u))
        # Extract embedded duration tokens in identifiers like Retention_100h_pct -> ('100', 'h')
        for m in re.finditer(r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)(h|hr|hrs|min|s|ms|nm|mm|cm|mA|mV|V|C)\b", txt):
            nu = "h" if m.group(2) in ("h", "hr", "hrs") else _norm_unit(m.group(2))
            nums.add(m.group(1))
            num_units.add((m.group(1), nu))
        # Bind CSV/TSV, Markdown, PPTX pipe tables & PPTX chart series units strictly to their own columns/series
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
            # Markdown table with |---| divider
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
            # PPTX extracted pipe table ("Col1 | Col2 | Col3" consecutive rows)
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
            # PPTX extracted chart series ("C2+ FE (%): 88.4, 87.9, 86.8")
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
    """Verify every numeric+unit claim in visible slide text (title, bullets, inline table, patches, notes, verified_metrics)."""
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
    for sp in sl.get("shape_patches", []) or []:
        if isinstance(sp, dict):
            for k in ("text", "replace"):
                if sp.get(k):
                    chunks.append(_STRUCT_REF_RE.sub(" ", strip_md_bold(sp[k])))
    for tp in sl.get("table_patches", []) or []:
        if isinstance(tp, dict):
            tp_v = tp.get("value") if "value" in tp else tp.get("text")
            if tp_v is not None:
                chunks.append(strip_md_bold(tp_v))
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
