"""Native chart, object-level revision, template binding and rendered-output controls."""

import sys

sys.dont_write_bytecode = True
import io, hashlib, re, math
from evidence import chart_rows, source, norm, format_speaker_notes, table_data


def set_shape_rect(sh, left=None, top=None, width=None, height=None):
    """Safely update placeholder/shape geometry without zeroing inherited xfrm dimensions in python-pptx."""
    cur_l, cur_t, cur_w, cur_h = (
        int(sh.left or 0),
        int(sh.top or 0),
        int(sh.width or 0),
        int(sh.height or 0),
    )
    sh.left = cur_l if left is None else int(left)
    sh.top = cur_t if top is None else int(top)
    sh.width = cur_w if width is None else int(width)
    sh.height = cur_h if height is None else int(height)


def infer_master_style_pt(doc, style_tag="bodyStyle", level=1, fallback=18.0):
    """Read master p:txStyles/<style_tag>/a:lvl<level>pPr/a:defRPr/@sz (read-only)."""
    try:
        import xml.etree.ElementTree as ET

        p_ns = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
        a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        root = ET.fromstring(doc.slide_masters[0]._element.xml)
        st = root.find(f".//{p_ns}{style_tag}")
        if st is not None:
            for lv in (level, 1):
                dr = st.find(f"{a_ns}lvl{lv}pPr/{a_ns}defRPr")
                if dr is not None and dr.attrib.get("sz"):
                    return int(dr.attrib["sz"]) / 100.0
    except Exception:
        pass
    return fallback


def compute_adaptive_body_pt(bullets, box_w_emu, box_h_emu, master_pt=24.0, floor_pt=14.0):
    """Return None to keep pure master font inheritance when bullets fit cleanly,
    or a readable scaled pt (>= floor_pt) when master font (e.g. 32pt) would overflow a narrow/dense box."""
    if not bullets or box_w_emu <= 0 or box_h_emu <= 0:
        return None
    w_in = box_w_emu / 914400.0
    h_in = box_h_emu / 914400.0
    avail_pt = h_in * 72.0 * 0.88

    def _needed_pt(pt_val):
        cpl = max(14, int((w_in * 72.0) / (pt_val * 0.56)))
        lines = 0
        for b in bullets:
            s = str(b or "").strip()
            # CJK counts roughly ~1.8 Latin chars in width
            eff_len = len(s) + int(0.8 * len(re.findall(r"[\u4e00-\u9fff]", s)))
            lines += max(1, math.ceil(eff_len / float(cpl)))
        return lines * (pt_val * 1.24) + max(0, len(bullets) - 1) * 5.5

    if _needed_pt(master_pt) <= avail_pt:
        return None
    pt = min(master_pt, 24.0)
    while pt > floor_pt + 0.1 and _needed_pt(pt) > avail_pt:
        pt = round(pt - 1.0, 1)
    return max(floor_pt, pt)


def strip_md_bold(text):
    return re.sub(r"\*\*([^*]+)\*\*", r"\1", str(text or ""))


def cjk_weighted_len(text):
    s = strip_md_bold(text)
    return len(s) + int(0.8 * len(re.findall(r"[\u4e00-\u9fff]", s)))


def format_title_safely(doc, title_sh, title_text, is_cover=False):
    """Write title cleanly without clipping top edge (preserves height via set_shape_rect & adapts oversized 44pt titles)."""
    import contextlib

    clean_title = strip_md_bold(title_text).strip()
    W = int(doc.slide_width)
    title_sh.text_frame.word_wrap = True
    if not is_cover and W > int(11.5 * 914400) and (title_sh.width or 0) < int(0.80 * W):
        new_w = min(int(0.89 * W), W - int(title_sh.left or 0) - int(0.05 * W))
        set_shape_rect(title_sh, width=new_w)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.enum.text import MSO_ANCHOR
            from pptx.util import Pt
        if not is_cover:
            title_sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    except Exception:
        Pt = None
    title_sh.text_frame.text = clean_title
    if not is_cover and Pt is not None:
        m_title_pt = infer_master_style_pt(doc, "titleStyle", level=1, fallback=32.0)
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


def keep_units(t):
    return re.sub(
        r"(?<=\d)[ \t]+(?=(?:µg|μg|mg|kg|mL|μL|µL|[fpnuμµmkMGT]?(?:W|V|A|Pa|J|Hz|Ω|mol|M)|mV|kPa|MPa|ms|min|km|nm|mm|cm|years?|stations?|GHz|MHz|kHz|Hz|mA|mol|ppm|mM|μM|µM|g|h|s|L|V|K|°C|°F|%)(?![A-Za-z]))",
        "\u00a0",
        t,
    )


def _append_md_runs(p, seg_text, font_pt=None, base_bold=False, Pt=None):
    parts = re.split(r"(\*\*[^*]+\*\*)", seg_text)
    for part in parts:
        if not part:
            continue
        is_b = base_bold
        txt = part
        if len(part) >= 4 and part.startswith("**") and part.endswith("**"):
            txt = part[2:-2]
            is_b = True
        r = p.add_run()
        r.text = txt
        if is_b:
            r.font.bold = True
        if font_pt and Pt is not None:
            r.font.size = Pt(font_pt)


def write_bullet_paragraph(p, text, font_pt=None):
    """Write a bullet paragraph with inline **bold** support and automatic bold lead-in before `:`/`：`."""
    import contextlib

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.util import Pt
    except ImportError:
        p.text = keep_units(strip_md_bold(text))
        return
    clean = keep_units(str(text))
    p.text = ""
    if "**" in clean:
        _append_md_runs(p, clean, font_pt=font_pt, base_bold=False, Pt=Pt)
    else:
        m = re.match(r"^([^:：\n]{2,36}[:：])(\s+.+)$", clean)
        if m:
            r1 = p.add_run()
            r1.text = m.group(1)
            r1.font.bold = True
            if font_pt:
                r1.font.size = Pt(font_pt)
            r2 = p.add_run()
            r2.text = m.group(2)
            if font_pt:
                r2.font.size = Pt(font_pt)
        else:
            r = p.add_run()
            r.text = clean
            if font_pt:
                r.font.size = Pt(font_pt)
    p.space_after = Pt(5)
    p.line_spacing = 1.12


def compute_proportional_col_widths(col_lens, total_w, min_frac=0.08):
    """Proportionally normalize column widths so sum(widths) == total_w and col 0 is never crushed."""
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


def extract_theme_accent_rgb(doc, fallback=(0x1E, 0x3A, 0x5F)):
    """Read template master theme accent1 RGB hex (read-only) for harmonized tables & KPI strips."""
    try:
        import xml.etree.ElementTree as ET

        for rel in doc.slide_masters[0].part.rels.values():
            if "theme" in str(rel.reltype):
                root = ET.fromstring(rel.target_part.blob)
                a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
                for tag in ("accent1", "dk2"):
                    el = root.find(f".//{a_ns}clrScheme/{a_ns}{tag}/{a_ns}srgbClr")
                    if el is not None and el.attrib.get("val") and len(el.attrib["val"]) == 6:
                        hx = el.attrib["val"]
                        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
                        # Avoid overly light accent for white header text contrast
                        if (0.299 * r + 0.587 * g + 0.114 * b) < 175:
                            return (r, g, b)
    except Exception:
        pass
    return fallback


def add_kpi_strip(doc, slide, cards, accent_rgb=(0x1E, 0x3A, 0x5F)):
    """Render up to 4 executive top KPI metric cards below the title placeholder with zero overlap.
    Returns the recommended fractional y_top for body/media below the KPI strip (or None if skipped)."""
    if not isinstance(cards, list) or not cards:
        return None
    if len(cards) > 4:
        raise ValueError("Move extra metric cards to another slide, up to four per slide")
    valid_cards = [
        c for c in cards if isinstance(c, dict) and (c.get("value") is not None or c.get("label"))
    ]
    if not valid_cards:
        return None
    import contextlib

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.dml.color import RGBColor
            from pptx.enum.shapes import MSO_SHAPE
            from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
            from pptx.util import Pt
    except ImportError:
        return None
    W, H = int(doc.slide_width), int(doc.slide_height)
    n = len(valid_cards)
    margin_x = int(0.055 * W)
    gap = int(0.016 * W)
    usable_w = W - 2 * margin_x - gap * (n - 1)
    card_w = max(1, usable_w // n)
    title_bottom = int(0.205 * H)
    if (
        slide.shapes.title is not None
        and slide.shapes.title.top is not None
        and slide.shapes.title.height is not None
    ):
        title_bottom = max(title_bottom, int(slide.shapes.title.top + slide.shapes.title.height))
    card_y = title_bottom + int(0.014 * H)
    if card_y > 0.37 * H:
        raise ValueError("Select a content layout with space for metric cards")
    card_h = int(0.130 * H)
    bar_h = max(1, int(0.009 * H))
    palette = [accent_rgb, (0x0F, 0x76, 0x6E), (0x1D, 0x4E, 0xD8), (0x7C, 0x3A, 0xED)]
    for ci, card in enumerate(valid_cards):
        cx = margin_x + ci * (card_w + gap)
        ar, ag, ab = palette[ci % len(palette)]
        box_sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, cx, card_y, card_w, card_h)
        box_sh.name = f"KPI Card {ci + 1}"
        box_sh.shadow.inherit = False
        box_sh.fill.solid()
        box_sh.fill.fore_color.rgb = RGBColor(0xF8, 0xFA, 0xFC)
        box_sh.line.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)
        box_sh.line.width = Pt(1.0)
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, cx, card_y, card_w, bar_h)
        bar.name = f"KPI Accent {ci + 1}"
        bar.shadow.inherit = False
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(ar, ag, ab)
        bar.line.fill.background()
        tf = box_sh.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = Pt(8)
        tf.margin_right = Pt(8)
        tf.margin_top = Pt(6)
        tf.margin_bottom = Pt(4)
        p_lbl = tf.paragraphs[0]
        p_lbl.alignment = PP_ALIGN.LEFT
        p_lbl.text = keep_units(strip_md_bold(str(card.get("label", "")).strip()))
        p_lbl.font.size = Pt(11.5 if n < 4 else 10.5)
        p_lbl.font.bold = True
        p_lbl.font.color.rgb = RGBColor(0x47, 0x55, 0x69)
        p_val = tf.add_paragraph()
        p_val.alignment = PP_ALIGN.LEFT
        p_val.space_before = Pt(1)
        val_txt = keep_units(strip_md_bold(str(card.get("value", "")).strip()))
        p_val.text = val_txt
        card_w_in = card_w / 914400.0
        eff_vlen = max(1, cjk_weighted_len(val_txt))
        fit_val_pt = min(
            21.0 if not card.get("delta") else 17.5,
            max(12.0, round((card_w_in * 72.0 - 16.0) / (eff_vlen * 0.62), 1)),
        )
        p_val.font.size = Pt(fit_val_pt)
        p_val.font.bold = True
        p_val.font.color.rgb = RGBColor(ar, ag, ab)
        delta_txt = strip_md_bold(str(card.get("delta", "")).strip())
        if delta_txt:
            p_d = tf.add_paragraph()
            p_d.alignment = PP_ALIGN.LEFT
            p_d.text = keep_units(delta_txt)
            p_d.font.size = Pt(9.0)
            p_d.font.color.rgb = RGBColor(0x33, 0x41, 0x55)
    return round((card_y + card_h) / float(H) + 0.022, 4)


def add_table(slide, area, root, cfg, accent_rgb=(0x1E, 0x3A, 0x5F)):
    """Render a native editable academic comparison table (from CSV/TSV or inline headers+rows)."""
    import contextlib

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.dml.color import RGBColor
            from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
            from pptx.util import Pt
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    grid = table_data(root, cfg)
    headers, rows = grid["headers"], grid["rows"]
    if isinstance(cfg, list):
        cfg = {}
    nrows = len(rows) + 1
    ncols = len(headers)
    if any(len(r) != ncols for r in rows):
        raise ValueError("table row width mismatch")
    x, y, w, h = area
    row_h = min(h, int(max(1, nrows) * (490000 if nrows < 7 else 405000)))
    if row_h / nrows < 225000:
        raise ValueError(
            f"Table needs {nrows} rows. Split the table across pages using start_row and max_rows."
        )
    y += max(0, (h - row_h) // 2)
    gf = slide.shapes.add_table(nrows, ncols, x, y, w, row_h)
    gf.name = "Table | " + str(cfg.get("source_rel") or cfg.get("title") or "comparison")
    tbl = gf.table
    # Normalized proportional column widths with CJK width weighting (Bug #3 fix: col 0 never crushed)
    col_lens = [
        max(4, min(32, max([cjk_weighted_len(headers[ci])] + [cjk_weighted_len(r[ci]) for r in rows])))
        for ci in range(ncols)
    ]
    widths_calc = compute_proportional_col_widths(col_lens, w, min_frac=0.08)
    for ci in range(ncols):
        tbl.columns[ci].width = widths_calc[ci]
    per_row_h = max(180000, row_h // max(1, nrows))
    for ri in range(nrows):
        tbl.rows[ri].height = per_row_h
    body_pt = 10.0 if (ncols >= 6 or nrows >= 9) else (11.5 if (ncols >= 5 or nrows >= 7) else 14.0)
    body_pt = min(body_pt, max(10.0, (per_row_h / 12700 - 6) / 1.3))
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
        p.text = keep_units(htxt)
        p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER
        p.font.bold = True
        p.font.size = Pt(body_pt)
        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for ri, row in enumerate(rows, 1):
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
            p.text = keep_units(val)
            p.alignment = (
                PP_ALIGN.LEFT
                if ci == 0
                else (PP_ALIGN.RIGHT if re.match(r"^[+\-]?\d", val.strip()) else PP_ALIGN.CENTER)
            )
            p.font.size = Pt(body_pt)
            if ci == 0:
                p.font.bold = True
            p.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
    return gf


def add_source_footer(doc, sl, item, idx, total):
    """Write a subtle non-overlapping slide-level source provenance footer on content slides."""
    if item.get("show_source_footer") is False or (
        idx == 1 and not any(item.get(k) for k in ("table", "chart", "image_rel", "pdf_crop"))
    ):
        return
    footer = str(item.get("source_footer") or "").strip()
    if not footer:
        ancs = item.get("source_anchors") or []
        assets = [
            item[k].get("source_rel")
            for k in ("table", "chart", "pdf_crop")
            if isinstance(item.get(k), dict)
        ]
        assets.append(item.get("image_rel"))
        footer = _footer_source(
            ancs, assets, idx, "zh" if re.search(r"[\u3400-\u9fff]", item.get("title", "")) else "en"
        )
    if not footer:
        return
    import contextlib

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.dml.color import RGBColor
            from pptx.util import Pt
    except ImportError:
        return
    # Prefer existing empty template footer placeholder (type 15) if present
    for ph in sl.placeholders:
        if (
            int(ph.placeholder_format.type) == 15
            and ph.has_text_frame
            and not ph.text_frame.text.strip()
        ):
            ph.text_frame.text = footer
            ph.text_frame.paragraphs[0].font.size = Pt(10)
            return
    W, H = doc.slide_width, doc.slide_height
    fx, fy, fw, fh = int(0.055 * W), int(0.925 * H), int(0.82 * W), int(0.048 * H)
    # Only add textbox footer if it does NOT overlap any non-empty existing shape
    for sh in sl.shapes:
        if sh.has_text_frame and not sh.text.strip():
            continue
        a, b, c, d = bounds(sh)
        if c <= 0 or d <= 0:
            continue
        if max(0, min(fx + fw, a + c) - max(fx, a)) * max(0, min(fy + fh, b + d) - max(fy, b)) > 0:
            return
    tb = sl.shapes.add_textbox(fx, fy, fw, fh)
    tb.name = "Source Footer"
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p.text = footer
    p.font.size = Pt(10)
    p.font.color.rgb = RGBColor(0x5A, 0x65, 0x77)


def render_deck_contact_sheet(png_paths, dest):
    """Stitch all rendered slide PNGs into one crisp 2-column visual audit contact sheet."""
    if not png_paths:
        return None
    import contextlib

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    resamp = getattr(Image, "Resampling", Image).LANCZOS
    thumbs = []
    for p in png_paths:
        try:
            with Image.open(p) as raw:
                rgb = raw.convert("RGB")
                rgb.thumbnail((640, 380), resample=resamp)
                thumbs.append((p.name, rgb))
        except Exception:
            continue
    if not thumbs:
        return None
    cols = 2 if len(thumbs) > 1 else 1
    rows = (len(thumbs) + cols - 1) // cols
    pad, hdr = 14, 22
    cw = max(im.width for _, im in thumbs)
    ch = max(im.height for _, im in thumbs)
    sheet = Image.new("RGB", (cols * (cw + pad) + pad, rows * (ch + hdr + pad) + pad), (244, 246, 250))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for i, (name, im) in enumerate(thumbs):
        r, c = divmod(i, cols)
        x = pad + c * (cw + pad)
        y = pad + r * (ch + hdr + pad)
        draw.text((x, y + 3), f"Slide {i + 1}: {name}", fill=(15, 23, 42), font=font)
        sheet.paste(im, (x, y + hdr))
        draw.rectangle(
            [x, y + hdr, x + im.width - 1, y + hdr + im.height - 1], outline=(148, 163, 184), width=1
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)
    return {"contact_sheet": dest.name, "slides": len(thumbs), "size": list(sheet.size)}


def bounds(s):
    return [int(getattr(s, k) or 0) for k in ("left", "top", "width", "height")]


def catalog(doc):
    return [
        {
            "index": i,
            "layouts": [
                {
                    "index": j,
                    "name": l.name,
                    "placeholders": [
                        dict(
                            idx=s.placeholder_format.idx,
                            kind=str(s.placeholder_format.type),
                            name=s.name,
                            emu=bounds(s),
                        )
                        for s in l.placeholders
                    ],
                }
                for j, l in enumerate(m.slide_layouts)
            ],
        }
        for i, m in enumerate(doc.slide_masters)
    ]


def objects(slide):
    return [
        {
            "id": s.shape_id,
            "name": s.name,
            "kind": str(s.shape_type),
            "emu": bounds(s),
            "placeholder": s.placeholder_format.idx if s.is_placeholder else None,
            "text": s.text if s.has_text_frame else "",
            "series": [v.name for v in s.chart.series] if s.has_chart else [],
        }
        for s in slide.shapes
    ]


def select_layout(doc, item, n):
    mi = item.get("master_index", 0)
    if type(mi) != int or not 0 <= mi < len(doc.slide_masters):
        raise ValueError("unknown master")
    layouts = doc.slide_masters[mi].slide_layouts
    li = item.get("layout_index", 0 if n == 1 or len(layouts) == 1 else 1)
    if type(li) != int or not 0 <= li < len(layouts):
        raise ValueError("unknown layout")
    if item.get("layout_name") and layouts[li].name != item["layout_name"]:
        raise ValueError("layout name does not match index")
    return layouts[li], li


def edit_runs(shape, old, new):
    if shape.has_text_frame and old and old not in shape.text and keep_units(old) in shape.text:
        old = keep_units(old)
        new = keep_units(new)
    if not shape.has_text_frame or not old or old == new or not isinstance(new, str) or "\n" in new:
        raise ValueError("invalid text patch")
    hits = []
    for para in shape.text_frame.paragraphs:
        if old in para.text:
            hits.append(para)
    if len(hits) != 1 or hits[0].text.count(old) != 1:
        raise ValueError("phrase absent or ambiguous")
    runs = hits[0].runs
    if "".join(run.text for run in runs) != hits[0].text:
        raise ValueError("paragraph includes fields or breaks")
    begin = hits[0].text.index(old)
    end = begin + len(old)
    full = hits[0].text
    if (
        old[0].isdigit()
        and begin
        and (
            full[begin - 1].isdigit() or full[begin - 1] in "+−-." or re.search(r"\d[eE]$", full[:begin])
        )
    ) or (old[-1].isdigit() and re.match(r"(?:\d|[.,]\d|[eE][+-]?\d)", full[end:])):
        raise ValueError("text patch would change only part of a number; supply the full quantity")
    if (
        begin
        and old[0].isascii()
        and old[0].isalpha()
        and full[begin - 1].isascii()
        and full[begin - 1].isalpha()
    ) or (
        end < len(full)
        and old[-1].isascii()
        and old[-1].isalpha()
        and full[end].isascii()
        and full[end].isalpha()
    ):
        raise ValueError("text patch splits an identifier or unit; supply the full phrase")
    offset = 0
    for run in runs:
        text = run.text
        until = offset + len(text)
        if offset < end and until > begin:
            run.text = (
                text[: max(0, begin - offset)]
                + (new if offset <= begin < until else "")
                + text[max(0, end - offset) :]
            )
        offset = until


def shape_by_id(slide, key):
    hits = [s for s in slide.shapes if s.shape_id == key]
    if len(hits) != 1:
        raise ValueError("cannot resolve shape_id " + str(key))
    return hits[0]


def box(doc, values):
    x, y, w, h = values
    if not (0 <= x < x + w <= 1.00000001 and 0 <= y < y + h <= 1.00000001):
        raise ValueError("box must fit slide")
    return tuple(round(a * b) for a, b in zip(values, [doc.slide_width, doc.slide_height] * 2))


def slot(slide, index):
    for s in slide.placeholders:
        if s.placeholder_format.idx == index:
            if int(s.placeholder_format.type) in (1, 3, 13, 15, 16):
                raise ValueError("reserved placeholder")
            return s
    raise ValueError("no placeholder idx " + str(index))


def target(doc, slide, item, field, default):
    if item.get(field + "_idx") is not None:
        return tuple(bounds(slot(slide, item[field + "_idx"])))
    return box(doc, item.get(field + "_box", default))


def chart_data(root, cfg):
    import contextlib, sys

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.chart.data import CategoryChartData
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    rows = chart_rows(root, cfg)
    data = CategoryChartData()
    data.categories = rows["labels"]
    for k, v in rows["values"].items():
        data.add_series(k, v)
    return data, rows


def _resolve_chart_type(kind_raw, XL_CHART_TYPE):
    k = str(kind_raw or "column").strip().lower().replace("-", "_").replace(" ", "_")
    mapping = {
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "bar_clustered": XL_CHART_TYPE.BAR_CLUSTERED,
        "horizontal_bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "stacked_bar": XL_CHART_TYPE.BAR_STACKED,
        "bar_stacked": XL_CHART_TYPE.BAR_STACKED,
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "column_clustered": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "clustered_column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "vertical_bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar_chart": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "stacked_column": XL_CHART_TYPE.COLUMN_STACKED,
        "column_stacked": XL_CHART_TYPE.COLUMN_STACKED,
        "line": XL_CHART_TYPE.LINE_MARKERS,
        "line_markers": XL_CHART_TYPE.LINE_MARKERS,
        "line_chart": XL_CHART_TYPE.LINE_MARKERS,
        "trend": XL_CHART_TYPE.LINE_MARKERS,
        "area": XL_CHART_TYPE.AREA,
        "pie": XL_CHART_TYPE.PIE,
    }
    if k not in mapping:
        raise ValueError("Choose a supported chart type instead of " + str(kind_raw))
    return mapping[k]


def add_chart(slide, area, root, cfg, accent_rgb=(0x1E, 0x3A, 0x5F)):
    import contextlib, sys

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.dml.color import RGBColor
            from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
            from pptx.util import Pt
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    data, rows = chart_data(root, cfg)
    raw_kind = str(cfg.get("kind") or cfg.get("chart_type") or "column").strip().lower()
    typ = _resolve_chart_type(raw_kind, XL_CHART_TYPE)
    if typ == XL_CHART_TYPE.PIE and (
        len(rows["values"]) != 1
        or min(next(iter(rows["values"].values()))) < 0
        or sum(next(iter(rows["values"].values()))) <= 0
    ):
        raise ValueError("A pie chart needs a single series with nonnegative parts and a positive total")
    gf = slide.shapes.add_chart(typ, *area, data)
    gf.name = "Data | " + rows["source"]
    ch = gf.chart
    ch.has_title = bool(cfg.get("title"))
    if cfg.get("title"):
        ch.chart_title.text_frame.text = strip_md_bold(str(cfg["title"]))
    ch.has_legend = len(rows["values"]) > 1 or typ == XL_CHART_TYPE.PIE
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
    palette = [
        accent_rgb,
        (0x0F, 0x76, 0x6E),
        (0xD9, 0x77, 0x06),
        (0x7C, 0x3A, 0xED),
        (0x25, 0x63, 0xEB),
    ]
    if typ != XL_CHART_TYPE.PIE:
        for si, ser in enumerate(ch.series):
            cr, cg, cb = palette[si % len(palette)]
            try:
                if typ in (XL_CHART_TYPE.LINE, XL_CHART_TYPE.LINE_MARKERS):
                    ser.format.line.color.rgb = RGBColor(cr, cg, cb)
                    ser.format.line.width = Pt(2.25)
                else:
                    ser.format.fill.solid()
                    ser.format.fill.fore_color.rgb = RGBColor(cr, cg, cb)
            except Exception:
                pass
        try:
            ch.category_axis.tick_labels.font.size = Pt(13)
            ch.value_axis.tick_labels.font.size = Pt(12)
            if cfg.get("axis_format"):
                ch.value_axis.tick_labels.number_format = cfg["axis_format"]
            if cfg.get("axis_title"):
                ch.value_axis.has_title = True
                ch.value_axis.axis_title.text_frame.text = strip_md_bold(cfg["axis_title"])
                ch.value_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(13)
            if min(v for series in rows["values"].values() for v in series) >= 0 and typ not in (
                XL_CHART_TYPE.LINE,
                XL_CHART_TYPE.LINE_MARKERS,
            ):
                ch.value_axis.minimum_scale = 0
        except Exception:
            pass
    if cfg.get("labels", True):
        try:
            plot = ch.plots[0]
            plot.has_data_labels = True
            plot.data_labels.font.size = Pt(13)
            plot.data_labels.number_format = cfg.get("format", "General")
            if typ in (XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.BAR_CLUSTERED):
                plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        except Exception:
            pass
    if typ == XL_CHART_TYPE.COLUMN_CLUSTERED and cfg.get("labels", True):
        try:
            peak = max(x for col in rows["values"].values() for x in col)
            if peak > 0:
                ch.value_axis.maximum_scale = math.ceil(peak * 1.22) if peak >= 5 else peak * 1.22
        except Exception:
            pass
    return gf


def _column_letter(column):
    text = ""
    while column:
        column, d = divmod(column - 1, 26)
        text = chr(65 + d) + text
    return text


def _read_embedded_data(shape):
    """Read the workbook a presenter opens with Edit Data independently of chart caches."""
    from xml.etree import ElementTree as ET
    import zipfile

    part = shape.chart.part.chart_workbook.xlsx_part
    if part is None:
        raise ValueError("An editable chart needs its embedded workbook")
    with zipfile.ZipFile(io.BytesIO(part.blob)) as z:
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            strings = [
                "".join(t.text or "" for t in item.iter(ns + "t")) for item in root.findall(ns + "si")
            ]
        root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        cells = {}
        for el in root.iter(ns + "c"):
            loc = el.get("r")
            if loc in cells:
                raise ValueError("Duplicate Excel cell " + str(loc))
            if el.find(ns + "f") is not None:
                raise ValueError(
                    "An embedded chart cell contains a formula. Use the cited numeric value."
                )
            value = el.findtext(ns + "v")
            t = el.get("t", "n")
            if t == "inlineStr":
                value = "".join(node.text or "" for node in el.iter(ns + "t"))
            elif value is None:
                continue
            elif t == "s":
                value = strings[int(value)]
            elif t == "n":
                value = float(value)
            cells[loc] = value
    return cells


def _verify_chart_cells(shape, rows, page):
    book = _read_embedded_data(shape)
    cache = read_chart(shape)

    def matches(a, b):
        return (
            type(a) in (int, float)
            and type(b) in (int, float)
            and math.isclose(a, b, rel_tol=5e-15, abs_tol=0)
        ) or a == b

    def check(ref, kind, source, cached):
        page.setdefault("chart_cells", []).append(
            dict(
                cell=ref,
                kind=kind,
                source=rows["source"],
                expected=source,
                workbook=book.get(ref),
                cache=cached,
                match=matches(source, book.get(ref)) and matches(source, cached),
            )
        )

    if len(cache["series"]) != len(rows["values"]) or len(cache["labels"]) != len(rows["labels"]):
        raise ValueError("The number of chart categories or series changed")
    for i, label in enumerate(rows["labels"], 2):
        check("A" + str(i), "category", label, cache["labels"][i - 2])
    for col, (key, values) in enumerate(rows["values"].items(), 2):
        name = _column_letter(col)
        actual = cache["series"][col - 2]
        check(name + "1", "series", key, actual["name"])
        if len(actual["values"]) != len(values):
            raise ValueError("The number of chart values changed")
        for i, y in enumerate(values, 2):
            check(name + str(i), "value", y, actual["values"][i - 2])
    conflicts = [r["cell"] for r in page["chart_cells"] if not r["match"]]
    if conflicts:
        raise ValueError("Check CSV, workbook and chart cache at " + ", ".join(conflicts[:8]))
    page["verified_chart_cells"] = len(page["chart_cells"])
    page["chart_workbook_sha256"] = hashlib.sha256(
        shape.chart.part.chart_workbook.xlsx_part.blob
    ).hexdigest()


def _footer_source(anchors, assets, idx, language):
    """Coalesce repeated filenames while keeping distinct page and line locators."""
    groups = {}
    for a in anchors:
        if not isinstance(a, dict):
            continue
        name = str(a.get("source_rel") or "").replace("\\", "/").split("/")[-1]
        loc = str(a.get("locator") or "").strip()
        if name:
            bucket = groups.setdefault(name, [])
            if loc and loc not in bucket:
                bucket.append(loc)
    for f in assets:
        if f:
            groups.setdefault(str(f).split("/")[-1], [])
    parts = []
    for name, locs in groups.items():
        if locs and all(re.fullmatch(r"L\d+", v) for v in locs):
            indexes = sorted(set(int(v[1:]) for v in locs))
            lines = []
            for i in indexes:
                if not lines or i != lines[-1][1] + 1:
                    lines.append([i, i])
                else:
                    lines[-1][1] = i
            locs = [f"L{a}" if a == b else f"L{a}–L{b}" for a, b in lines]
        parts.append(name + (" (" + ", ".join(locs) + ")" if locs else ""))
    prefix = "来源  " if language == "zh" else "Source: "
    footer = "  ·  ".join(parts)
    if cjk_weighted_len(footer) > 106:
        first = parts[0] if cjk_weighted_len(parts[0]) <= 70 else ""
        footer = "  ·  ".join(x for x in (first, f"evidence-map.csv / p. {idx}") if x)
    return prefix + footer if footer else ""


def read_chart(shape):
    ch = shape.chart
    return {
        "labels": [str(v.label) for v in ch.plots[0].categories],
        "series": [{"name": s.name, "values": list(s.values)} for s in ch.series],
    }


def patch(slide, item, root):
    records = []
    for task in item.get("patches", []):
        obj = shape_by_id(slide, task["shape_id"])
        edit_runs(obj, task["old"], task["new"])
        records.append(dict(task, shape_name=obj.name))
    if item.get("chart"):
        cfg = item["chart"]
        obj = shape_by_id(slide, cfg["shape_id"])
        if not obj.has_chart:
            raise ValueError("selected object is not a chart")
        old = read_chart(obj)
        if cfg.get("expected_labels") != old["labels"]:
            raise ValueError("category precondition failed")
        data, rows = chart_data(root, cfg)
        if len(old["series"]) != len(rows["values"]):
            raise ValueError("number of chart series changed")
        if rows["labels"] != old["labels"] and not cfg.get("allow_category_change"):
            raise ValueError("New category order differs. Reconcile the table first.")
        if [a["name"] for a in old["series"]] != list(rows["values"]) and not cfg.get(
            "allow_series_rename"
        ):
            raise ValueError("Series name, order or unit changed")
        axis = obj.chart.value_axis
        values = [x for col in rows["values"].values() for x in col]
        if axis.minimum_scale is not None and min(values) < axis.minimum_scale:
            if not cfg.get("allow_axis_change"):
                raise ValueError("Updated data below fixed axis minimum")
            axis.minimum_scale = None
        if axis.maximum_scale is not None and max(values) > axis.maximum_scale:
            if not cfg.get("allow_axis_change"):
                raise ValueError("Updated data above fixed axis maximum")
            axis.maximum_scale = None
        obj.chart.replace_data(data)
        if (
            cfg.get("allow_axis_change")
            and "COLUMN_CLUSTERED" in str(obj.chart.chart_type)
            and obj.chart.value_axis.maximum_scale is not None
        ):
            peak = max(x for col in rows["values"].values() for x in col)
            if peak > 0:
                obj.chart.value_axis.maximum_scale = max(obj.chart.value_axis.maximum_scale, peak * 1.22)
        records.append(
            dict(shape_id=obj.shape_id, before_chart=old, after_chart=read_chart(obj), source=rows)
        )
    return records


def _svg_blob_to_png(blob):
    """Best-effort SVG-to-PNG conversion (cairosvg / rsvg-convert / soffice) so SVG assets never crash Pillow."""
    head = blob[:512].lstrip()
    if not (head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in blob[:2048])):
        return blob
    try:
        import cairosvg  # type: ignore

        return cairosvg.svg2png(bytestring=blob, scale=2.0)
    except Exception:
        pass
    import pathlib, shutil, subprocess, tempfile

    for cmd_name in ("rsvg-convert", "inkscape"):
        exe = shutil.which(cmd_name)
        if exe:
            try:
                with tempfile.TemporaryDirectory() as td:
                    sp = pathlib.Path(td) / "in.svg"
                    dp = pathlib.Path(td) / "out.png"
                    sp.write_bytes(blob)
                    if cmd_name == "rsvg-convert":
                        r = subprocess.run(
                            [exe, "-d", "180", "-p", "180", "-o", str(dp), str(sp)],
                            capture_output=True,
                            timeout=25,
                        )
                    else:
                        r = subprocess.run(
                            [exe, str(sp), "--export-type=png", f"--export-filename={dp}"],
                            capture_output=True,
                            timeout=25,
                        )
                    if r.returncode == 0 and dp.is_file():
                        return dp.read_bytes()
            except Exception:
                pass
    raise ValueError(
        "SVG rasterization unavailable (convert SVG to PNG/PDF or install cairosvg/rsvg-convert)"
    )


def picture(slide, area, blob):
    import contextlib, sys

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    blob = _svg_blob_to_png(blob)
    with Image.open(io.BytesIO(blob)) as pic:
        iw, ih = pic.size
    x, y, w, h = area
    k = min(w / iw, h / ih)
    a, b = round(k * iw), round(k * ih)
    return slide.shapes.add_picture(io.BytesIO(blob), x + (w - a) // 2, y + (h - b) // 2, a, b)


def migrate(slide, area, root, spec, item):
    import contextlib, sys

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx import Presentation
            from pptx.chart.data import CategoryChartData
            from pptx.util import Pt
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    cfg = item["transfer"]
    old = Presentation(str(source(root, spec["starting_deck_rel"])))
    if not 1 <= cfg["slide"] <= len(old.slides):
        raise ValueError("invalid source slide")
    obj = shape_by_id(old.slides[cfg["slide"] - 1], cfg["shape_id"])
    if obj.has_chart:
        if len(obj.chart.plots) != 1:
            raise ValueError("combo chart needs manual migration")
        data = read_chart(obj)
        if not data["labels"] or any(v is None for s in data["series"] for v in s["values"]):
            raise ValueError("missing chart categories or observations")
        typ = obj.chart.chart_type
        if not any(
            x in str(typ) for x in ("BAR_CLUSTERED", "COLUMN_CLUSTERED", "LINE_MARKERS", "LINE (")
        ):
            raise ValueError("unsupported chart type for transfer")
        native = CategoryChartData()
        native.categories = data["labels"]
        for s in data["series"]:
            native.add_series(s["name"], s["values"])
        new = slide.shapes.add_chart(typ, *area, native)
        graph = new.chart
        graph.has_title = False
        graph.has_legend = obj.chart.has_legend
        if graph.has_legend:
            graph.legend.position = obj.chart.legend.position
            graph.legend.include_in_layout = obj.chart.legend.include_in_layout
            graph.legend.font.size = Pt(12)
        elif len(data["series"]) > 1 and not cfg.get("direct_labels"):
            raise ValueError(
                "Check direct labels before transferring a multiseries chart without a legend"
            )
        graph.value_axis.maximum_scale = obj.chart.value_axis.maximum_scale
        graph.value_axis.minimum_scale = obj.chart.value_axis.minimum_scale
        for axis in ("category_axis", "value_axis"):
            old_axis, new_axis = getattr(obj.chart, axis), getattr(graph, axis)
            new_axis.tick_labels.font.size = Pt(13)
            if not old_axis.tick_labels.number_format_is_linked:
                new_axis.tick_labels.number_format = old_axis.tick_labels.number_format
            if old_axis.reverse_order:
                new_axis.reverse_order = True
            if old_axis.has_title:
                new_axis.has_title = True
                new_axis.axis_title.text_frame.text = old_axis.axis_title.text_frame.text
                new_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(13)
        if obj.chart.has_title:
            graph.chart_title.text_frame.text = obj.chart.chart_title.text_frame.text
        if obj.chart.plots[0].has_data_labels:
            plot = graph.plots[0]
            plot.has_data_labels = True
            plot.data_labels.number_format = obj.chart.plots[0].data_labels.number_format
            plot.data_labels.font.size = Pt(15)
            if obj.chart.plots[0].data_labels.position is not None:
                plot.data_labels.position = obj.chart.plots[0].data_labels.position
        if read_chart(new) != data:
            raise ValueError("chart transfer altered data")
    elif obj.has_table:
        table = obj.table
        if any(c.is_merge_origin or c.is_spanned for c in table.iter_cells()):
            raise ValueError("merged table requires explicit remapping")
        new = slide.shapes.add_table(len(table.rows), len(table.columns), *area)
        for i, r in enumerate(table.rows):
            for j, c in enumerate(r.cells):
                new.table.cell(i, j).text = c.text
    elif obj.shape_type == 13:
        crop = {side: float(getattr(obj, "crop_" + side)) for side in ("top", "bottom", "left", "right")}
        geom = obj._element.xpath("./p:spPr/a:prstGeom")
        if (
            obj.rotation
            or obj._element.xpath(
                "./p:spPr/a:xfrm[@flipH='1' or @flipV='1' or @flipH='true' or @flipV='true']"
            )
            or any(g.get("prst") != "rect" for g in geom)
        ):
            raise ValueError("review rotated, flipped or masked picture before transfer")
        if (
            any(v < 0 for v in crop.values())
            or crop["left"] + crop["right"] >= 1
            or crop["top"] + crop["bottom"] >= 1
        ):
            raise ValueError("source picture has unsupported crop")
        if any(crop.values()):
            if not cfg.get("preserve_crop"):
                raise ValueError("review crop before setting preserve_crop")
            x, y, w, h = area
            scale = min(w / obj.width, h / obj.height)
            a, b = round(obj.width * scale), round(obj.height * scale)
            new = slide.shapes.add_picture(
                io.BytesIO(obj.image.blob), x + (w - a) // 2, y + (h - b) // 2, a, b
            )
            for side, v in crop.items():
                setattr(new, "crop_" + side, v)
            if new.image.blob != obj.image.blob or any(
                abs(getattr(new, "crop_" + side) - v) > 1e-5 for side, v in crop.items()
            ):
                raise ValueError("source image or crop changed")
        else:
            new = picture(slide, area, obj.image.blob)
    else:
        raise ValueError("transfer supports native simple chart, unmerged table or uncropped picture")
    new.name = f"Source slide {cfg['slide']} object {cfg['shape_id']}"
    return new


def clip_pdf(root, cfg):
    import contextlib

    with contextlib.redirect_stdout(sys.stderr):
        try:
            import pymupdf as pdf
        except ImportError:
            import fitz as pdf
    with pdf.open(str(source(root, cfg["source_rel"]))) as doc:
        n = cfg["page"]
        if type(n) != int or not 1 <= n <= len(doc):
            raise ValueError("unknown PDF page")
        pg = doc[n - 1]
        area = pdf.Rect(*cfg["rect_pt"])
        if pg.rotation or area.is_empty or not pg.rect.contains(area):
            raise ValueError("review rotation or PDF crop")
        scale = min(4, 2400 / max(area.width, area.height))
        pix = pg.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=area, alpha=False)
        if pix.is_unicolor:
            raise ValueError("blank crop")
        return pix.tobytes("png")


def render_content(
    doc, sl, root, spec, item, body, has_body, kpi_y_top=None, accent_rgb=(0x1E, 0x3A, 0x5F)
):
    import contextlib, sys

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.util import Pt
            from pptx.dml.color import RGBColor
            from pptx.enum.text import PP_ALIGN
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    kind = [k for k in ("chart", "table", "image_rel", "transfer", "pdf_crop") if item.get(k)]
    if len(kind) > 1:
        raise ValueError("conflicting media types")
    y_top = float(kpi_y_top) if kpi_y_top else 0.235
    y_h = max(0.35, round(0.890 - y_top, 4))
    if not kind:
        if has_body and kpi_y_top and "body_idx" not in item:
            bx, by, bw, bh = box(doc, item.get("body_box", [0.055, y_top, 0.89, y_h]))
            set_shape_rect(body, left=bx, top=by, width=bw, height=bh)
            body.text_frame.word_wrap = True
            bullets_list = [str(b).strip() for b in item.get("bullets", []) if str(b).strip()]
            m_body_pt = infer_master_style_pt(doc, "bodyStyle", level=1, fallback=24.0)
            fit_pt = compute_adaptive_body_pt(bullets_list, bw, bh, master_pt=m_body_pt, floor_pt=14.0)
            if fit_pt is not None:
                for para in body.text_frame.paragraphs:
                    para.space_after = Pt(4)
                    para.line_spacing = 1.10
                    for run in para.runs:
                        run.font.size = Pt(fit_pt)
        return
    media_side = str(item.get("media_side") or "right").strip().lower()
    if has_body:
        if "body_idx" not in item:
            default_body = (
                [0.565, y_top + 0.005, 0.38, y_h - 0.01]
                if media_side == "left"
                else [0.055, y_top + 0.005, 0.38, y_h - 0.01]
            )
            bx, by, bw, bh = box(doc, item.get("body_box", default_body))
            set_shape_rect(body, left=bx, top=by, width=bw, height=bh)
        body.text_frame.word_wrap = True
        # Re-check adaptive body font size now that body box dimensions are finalized
        bullets_list = [str(b).strip() for b in item.get("bullets", []) if str(b).strip()]
        m_body_pt = infer_master_style_pt(doc, "bodyStyle", level=1, fallback=24.0)
        fit_pt = compute_adaptive_body_pt(
            bullets_list, int(body.width or 0), int(body.height or 0), master_pt=m_body_pt, floor_pt=13.5
        )
        if fit_pt is not None:
            for para in body.text_frame.paragraphs:
                para.space_after = Pt(3.5)
                para.line_spacing = 1.08
                for run in para.runs:
                    run.font.size = Pt(fit_pt)
    if has_body:
        default_media = (
            [0.055, y_top, 0.485, y_h] if media_side == "left" else [0.455, y_top, 0.485, y_h]
        )
    else:
        default_media = [0.06, y_top, 0.88, y_h]
    x, y, w, h = target(doc, sl, item, "media", default_media)
    if min(w, h) <= 0:
        raise ValueError("empty media placeholder")
    caption = table_caption(root, item.get("table"), item.get("caption"))
    lines = max(1, math.ceil(cjk_weighted_len(caption) * 6.8 / max(1, w / 12700 - 15)))
    ch = round(max(0.062 * doc.slide_height, (lines * 16 + 8) * 12700)) if caption else 0
    if ch >= h * 0.5:
        raise ValueError("Shorten the caption or enlarge the media area")
    area = (x, y, w, h - ch)
    if kind[0] == "image_rel":
        picture(sl, area, source(root, item["image_rel"]).read_bytes())
    if kind[0] == "pdf_crop":
        picture(sl, area, clip_pdf(root, item["pdf_crop"]))
    if kind[0] == "chart":
        add_chart(sl, area, root, item["chart"], accent_rgb=accent_rgb)
    if kind[0] == "table":
        add_table(sl, area, root, item["table"], accent_rgb=accent_rgb)
    if kind[0] == "transfer":
        migrate(sl, area, root, spec, item)
    if caption:
        obj = sl.shapes.add_textbox(x, y + h - ch, w, ch)
        obj.name = "Figure caption"
        obj.text_frame.text = caption
        obj.text_frame.word_wrap = True
        para = obj.text_frame.paragraphs[0]
        para.font.size = Pt(12)
        para.font.color.rgb = RGBColor(60, 83, 104)
        para.alignment = PP_ALIGN.CENTER
        if kind[0] == "table":
            table = next((q for q in reversed(list(sl.shapes)) if q.has_table), None)
            if table:
                obj.top = min(obj.top, table.top + table.height + int(0.014 * doc.slide_height))


def format_plain_slide(doc, slide, item, body, cover, idx, total, accent):
    """Adapt the built-in title and body placeholders to the widescreen canvas."""
    try:
        from pptx.util import Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE
        from pptx.oxml.xmlchemy import OxmlElement
    except ImportError as exc:
        raise RuntimeError("Install python-pptx for editable slide layouts.") from exc
    w, h = doc.slide_width, doc.slide_height
    color = RGBColor(*accent)
    ink = RGBColor(21, 47, 66)
    main = RGBColor(43, 64, 82)

    def place(sh, rect):
        set_shape_rect(sh, *box(doc, rect))
        tf = sh.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        return tf

    def rules(y, width):
        line = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, int(0.055 * w), int(y * h), int(width * w), int(0.005 * h)
        )
        line.name = "Section rule"
        line.fill.solid()
        line.fill.fore_color.rgb = color
        line.line.fill.background()
        line.shadow.inherit = False

    def font(para, size, bold, colour):
        para.alignment = PP_ALIGN.LEFT
        para.space_before = Pt(0)
        para.space_after = Pt(0)
        para.line_spacing = 1.08
        props = para._p.get_or_add_pPr()
        props.set("marL", "0")
        props.set("indent", "0")
        for old in list(props):
            if old.tag.split("}")[-1].startswith("bu"):
                props.remove(old)
        bullet = OxmlElement("a:buNone")
        props.insert_element_before(bullet, "a:tabLst", "a:defRPr", "a:extLst")
        for run in para.runs:
            run.font.size = Pt(size)
            run.font.name = "Calibri"
            run.font.bold = bool(bold or run.font.bold)
            run.font.color.rgb = colour
            rpr = run._r.get_or_add_rPr()
            east = rpr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
            if east is None:
                east = OxmlElement("a:ea")
                rpr.insert_element_before(
                    east, "a:cs", "a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:extLst"
                )
            east.set("typeface", "Microsoft YaHei")

    title = slide.shapes.title
    if title is not None:
        tf = place(title, [0.055, 0.275, 0.89, 0.225] if cover else [0.055, 0.038, 0.89, 0.138])
        size = compute_adaptive_body_pt(
            [title.text],
            title.width,
            title.height,
            master_pt=37 if cover else 28,
            floor_pt=23 if cover else 18,
        )
        for para in tf.paragraphs:
            font(para, size or (37 if cover else 28), True, ink)
        rules(0.251 if cover else 0.182, 0.085 if cover else 0.078)
    if (
        body is not None
        and body.has_text_frame
        and body.text.strip()
        and "body_idx" not in item
        and "body_box" not in item
    ):
        media = any(item.get(k) for k in ("image_rel", "chart", "table", "pdf_crop", "transfer"))
        if cover:
            tf = place(body, [0.055, 0.50, 0.86, 0.217])
        elif not (media or item.get("kpi_cards")):
            tf = place(body, [0.055, 0.24, 0.85, 0.615])
        else:
            tf = body.text_frame
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        ideal = 19 if media or cover else 22
        items = [p.text for p in tf.paragraphs]
        pts = (
            compute_adaptive_body_pt(items, body.width, body.height, master_pt=ideal, floor_pt=14)
            or ideal
        )
        for i, para in enumerate(tf.paragraphs):
            font(para, pts, False, main)
            if i:
                para.space_before = Pt(12 if pts >= 18 else 6)
    if idx > 1 and item.get("show_page_number", True):
        tb = slide.shapes.add_textbox(*box(doc, [0.882, 0.925, 0.063, 0.048]))
        tb.name = "Page number"
        tf = place(tb, [0.882, 0.925, 0.063, 0.048])
        tf.text = f"{idx:02d} / {total:02d}"
        para = tf.paragraphs[0]
        font(para, 10, True, color)
        para.alignment = PP_ALIGN.RIGHT


def table_caption(root, cfg, caption):
    text = strip_md_bold(caption or "")
    if cfg:
        data = table_data(root, cfg)
        if data.get("omitted_rows"):
            first, last, n = data["first_record"], data["last_record"], data["total_rows"]
            suffix = (
                f"第 {first}–{last} 行，共 {n} 行"
                if re.search(r"[\u4e00-\u9fff]", text + "".join(data["headers"]))
                else f"Rows {first}–{last} of {n}"
            )
            text = "  ·  ".join(x for x in (text, suffix) if x)
    return text


def _grid_from_shape(shape):
    return [[norm(cell.text) for cell in row.cells] for row in shape.table.rows]


def _readback(slide, active, entry, page, issues, n, root):
    grids = [_grid_from_shape(sh) for sh in active if sh.has_table]
    page["tables"] = grids
    if entry.get("table"):
        data = table_data(root, entry["table"])
        expected = [[norm(v) for v in row] for row in [data["headers"], *data["rows"]]]
        page["verified_table_cells"] = sum(map(len, expected)) if expected in grids else 0
        matched = expected in grids
        if not matched:
            issues.append(f"p{n}: table headers or cells changed")
        actual = grids[grids.index(expected)] if matched else grids[0] if len(grids)==1 else []
        columns = data.get("source_headers", data["headers"])
        page["table_readback"] = dict(matched=matched,
            verified_cells=sum(map(len,expected[1:])) if matched else 0,
            header_cells=len(columns) if matched else 0, omitted_rows=data.get("omitted_rows",0),
            headers=data["headers"], source_headers=columns, header_review=data.get("header_review",""))
        cells = []
        for row_number, row in enumerate(expected[1:], data.get("first_record",1)):
            row_index = row_number - data.get("first_record",1) + 1
            for col, value in enumerate(row):
                found = actual[row_index][col] if row_index < len(actual) and col < len(actual[row_index]) else None
                cells.append(dict(page=n, source=data.get("source","inline"), record=row_number,
                                  column=columns[col], display=data["headers"][col], expected=value,
                                  observed=found, match=value==found))
        page["table_cells"] = cells
        if "source" in data:
            page["table_selection"] = {
                k: data[k]
                for k in (
                    "source",
                    "first_record",
                    "last_record",
                    "omitted_rows",
                    "total_rows",
                    "sha256",
                )
            }
    if entry.get("image_rel"):
        digest = hashlib.sha256(
            _svg_blob_to_png(source(root, entry["image_rel"]).read_bytes())
        ).hexdigest()
        if not any(pic["sha256"] == digest for pic in page["picture_crops"]):
            issues.append(f"p{n}: embedded image differs from source")
    cap = table_caption(root, entry.get("table"), entry.get("caption"))
    if cap and any(entry.get(k) for k in ("image_rel", "pdf_crop", "chart", "table", "transfer")):
        if not any(norm(cap) == norm(sh.text) for sh in active if sh.name == "Figure caption"):
            issues.append(f"p{n}: caption mismatch")
    for i, card in enumerate(entry.get("kpi_cards") or [], 1):
        if not isinstance(card, dict):
            continue
        wanted = [
            norm(strip_md_bold(str(card[k])))
            for k in ("label", "value", "delta")
            if card.get(k) is not None and str(card[k]).strip()
        ]
        actual = [norm(sh.text) for sh in active if sh.name == f"KPI Card {i}" and sh.has_text_frame]
        if wanted and " ".join(wanted) not in actual:
            issues.append(f"p{n}: metric card {i} differs from plan")


def snapshot(slide):
    tokens = [slide._element.xml]
    if slide.has_notes_slide:
        tokens.append(slide.notes_slide._element.xml)
    for obj in slide.shapes:
        if obj.has_chart:
            tokens.append(str(read_chart(obj)))
        if obj.shape_type == 13:
            tokens.append(hashlib.sha256(obj.image.blob).hexdigest())
    return hashlib.sha256("\n".join(tokens).encode()).hexdigest()


def inspect_page(slide, entry, page, issues, n, root):
    active = []
    charts = []
    for sh in slide.shapes:
        if sh.has_chart:
            charts.append(read_chart(sh))
        if (
            sh.has_chart
            or sh.has_table
            or sh.shape_type == 13
            or (sh.has_text_frame and sh.text.strip())
        ):
            active.append(sh)
    page["picture_crops"] = [
        dict(
            shape_id=sh.shape_id,
            sha256=hashlib.sha256(sh.image.blob).hexdigest(),
            crop={k: float(getattr(sh, "crop_" + k)) for k in ("left", "right", "top", "bottom")},
        )
        for sh in active
        if sh.shape_type == 13
    ]
    page["charts"] = charts
    page["table_count"] = sum(1 for sh in active if sh.has_table)
    page["shape_ids"] = [sh.shape_id for sh in active]
    page["visible_text"] = [sh.text for sh in active if sh.has_text_frame and sh.text.strip()]
    page["notes"] = (
        slide.notes_slide.notes_text_frame.text
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame
        else ""
    )
    _readback(slide, active, entry, page, issues, n, root)
    exp_notes = format_speaker_notes(entry.get("speaker_notes"))
    if exp_notes and not entry.get("keep_notes") and norm(page["notes"]) != norm(exp_notes):
        issues.append(f"p{n}: notes changed")
    if entry.get("pdf_crop") and not page["figures"]:
        issues.append(f"p{n}: missing PDF crop")
    if entry.get("chart"):
        data = chart_rows(root, entry["chart"])
        cfg = entry["chart"]
        choices = [
            shape
            for shape in active
            if shape.has_chart and (not cfg.get("shape_id") or shape.shape_id == cfg["shape_id"])
        ]
        try:
            if len(choices) != 1:
                raise ValueError("Choose one matching native chart")
            _verify_chart_cells(choices[0], data, page)
        except Exception as exc:
            issues.append(f"p{n}: chart differs from CSV. {exc}")
    if entry.get("transfer") and not any(
        sh.name == f"Source slide {entry['transfer']['slide']} object {entry['transfer']['shape_id']}"
        for sh in active
    ):
        issues.append(f"p{n}: missing transferred object")
    for k, sh in enumerate(active):
        x, y, w, h = bounds(sh)
        for other in active[:k]:
            if {sh.name.rsplit(" ", 1)[0], other.name.rsplit(" ", 1)[0]} == {
                "KPI Card",
                "KPI Accent",
            } and sh.name.split()[-1] == other.name.split()[-1]:
                continue
            a, b, c, d = bounds(other)
            area = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
            if area > 0.045 * max(1, min(w * h, c * d)):
                page.setdefault("overlap_candidates", []).append([other.name, sh.name])
    for txt in entry.get("bullets", []):
        if norm(strip_md_bold(txt)) not in norm(" ".join(page["visible_text"])):
            issues.append(f"p{n}: body text missing")


def pdf_check(pg, page, n, issues):
    import unicodedata

    def compact(t):
        return (
            re.sub(r"\s+", "", unicodedata.normalize("NFKC", t)).replace("−", "-").replace("\u00ad", "")
        )

    visible = compact(pg.get_text())
    page["pdf_fonts"] = sorted({s[3] for s in pg.get_fonts()})
    page["pdf_text_check"] = True
    if "\ufffd" in visible or any(
        c[1] == 0 and c[0] > 32
        for run in getattr(pg, "get_texttrace", lambda: [])()
        for c in run["chars"]
    ):
        issues.append(f"p{n}: missing glyph in PDF")
    if hasattr(pg, "rect"):
        try:
            import pymupdf as _pm_mod  # type: ignore

            _clip_kw = {"clip": _pm_mod.INFINITE_RECT()}
        except Exception:
            _clip_kw = {}
        try:
            _blocks = pg.get_text("dict", flags=0, **_clip_kw)["blocks"]
        except TypeError:
            _blocks = pg.get_text("dict", flags=0)["blocks"]
        runs = [
            s for blk in _blocks for ln in blk.get("lines", []) for s in ln["spans"] if s["text"].strip()
        ]
        page["min_text_pt"] = round(min((s["size"] for s in runs), default=0), 2)
        page["rendered_text_runs"] = len(runs)
        # Ignore benign master header/footer edge bands when checking genuine body overflow
        body_overflow = any(
            (s["bbox"][0] < -4 or s["bbox"][2] > pg.rect.width + 4 or s["bbox"][3] > pg.rect.height + 2)
            and not (s["bbox"][3] <= pg.rect.height * 0.14 or s["bbox"][1] >= pg.rect.height * 0.89)
            for s in runs
        )
        if body_overflow:
            issues.append(f"p{n}: text extends beyond the PDF page")
    missing = [
        t[:90] for line in page["visible_text"] for t in line.splitlines() if compact(t) not in visible
    ]
    missing_cells = [
        cell
        for grid in page.get("tables", [])
        for row in grid
        for cell in row
        if compact(cell) and compact(cell) not in visible
    ]
    if missing_cells:
        issues.append(f"p{n}: PDF table cells not visible {missing_cells[:3]}")
    if missing:
        page["review_text"] = missing
        issues.append(f"p{n}: PDF text mismatch; check clipping, font or reading order")


def _is_protected_fixfit_shape(sl, sh, slide_h):
    """Protect titles (idx==0), master footers/dates/slide-numbers, KPI cards, and captions from fixfit."""
    title_sh = sl.shapes.title
    if title_sh is not None and sh.shape_id == title_sh.shape_id:
        return True
    if sh.is_placeholder:
        ph_idx = sh.placeholder_format.idx
        ph_type = int(sh.placeholder_format.type)
        if ph_idx == 0 or ph_type in (1, 3, 13, 14, 15, 16):
            return True
    nm = (sh.name or "").lower()
    if any(k in nm for k in ("footer", "header", "kpi", "caption", "slide number", "date")):
        return True
    if slide_h > 0 and sh.top is not None and sh.height is not None:
        if sh.top >= int(0.86 * slide_h) or (sh.top + sh.height) <= int(0.17 * slide_h):
            return True
    return False


def _infer_body_inherited_pt(sh, para, doc=None):
    """Inspect explicit, layout, or slide-master body font size without blindly forcing 12pt."""
    if para.font.size is not None:
        return para.font.size.pt
    try:
        lvl = int(para.level or 0) + 1
        a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        for el in sh._element.iter(f"{a_ns}lvl{lvl}pPr"):
            dr = el.find(f"{a_ns}defRPr")
            if dr is not None and dr.attrib.get("sz"):
                return int(dr.attrib["sz"]) / 100.0
    except Exception:
        pass
    if doc is not None:
        return infer_master_style_pt(doc, "bodyStyle", level=int(para.level or 0) + 1, fallback=None)
    return None


def fixfit_slides(pptx_path, page_numbers, pass_idx=1):
    """Targeted PDF-overflow auto-repair: gently shrink ONLY overflowing body text (floor >= 13pt),
    strictly protecting titles, footers, page numbers, and inherited master styles."""
    import contextlib

    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx import Presentation
            from pptx.enum.text import MSO_AUTO_SIZE
            from pptx.util import Pt
    except ImportError:
        return []
    prs = Presentation(str(pptx_path))
    slide_h = int(prs.slide_height)
    repairs = []
    scale = 0.90 if pass_idx == 1 else 0.88
    min_body = 13.0
    for pnum in sorted(set(page_numbers)):
        if not (1 <= pnum <= len(prs.slides)):
            continue
        sl = prs.slides[pnum - 1]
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
                inh_pt = _infer_body_inherited_pt(sh, para, doc=prs)
                if para.runs:
                    for run in para.runs:
                        if run.font.size is not None:
                            cur = run.font.size.pt
                            if cur > min_body + 0.1:
                                run.font.size = Pt(max(min_body, round(cur * scale, 1)))
                                adjusted += 1
                        elif inh_pt is not None and inh_pt > min_body + 0.5:
                            run.font.size = Pt(max(min_body, round(inh_pt * scale, 1)))
                            adjusted += 1
                elif para.font.size is not None:
                    cur = para.font.size.pt
                    if cur > min_body + 0.1:
                        para.font.size = Pt(max(min_body, round(cur * scale, 1)))
                        adjusted += 1
        if adjusted:
            repairs.append(
                {"slide": pnum, "pass": pass_idx, "runs_adjusted": adjusted, "floor_pt": min_body}
            )
    if repairs:
        prs.save(str(pptx_path))
    return repairs
