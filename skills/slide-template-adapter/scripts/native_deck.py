"""Native chart, object-level revision, template binding and rendered-output controls."""
import sys
sys.dont_write_bytecode=True
import io, hashlib, re, math
from evidence import chart_rows, source, norm, format_speaker_notes

def keep_units(t):
    return re.sub(r"(?<=\d)[ \t]+(?=(?:µg|μg|mg|kg|mL|μL|µL|[fpnuμµmkMGT]?(?:W|V|A|Pa|J|Hz|Ω|mol|M)|mV|kPa|MPa|ms|min|km|nm|mm|cm|years?|stations?|GHz|MHz|kHz|Hz|mA|mol|ppm|mM|μM|µM|g|h|s|L|V|K|°C|°F|%)(?![A-Za-z]))","\u00a0",t)

def write_bullet_paragraph(p, text, font_pt=None):
    """Write a bullet paragraph with bold lead-in before `:`/`：` for rapid academic scannability."""
    import contextlib
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.util import Pt
    except ImportError:
        p.text = keep_units(text)
        return
    clean = keep_units(str(text))
    m = re.match(r"^([^:：\n]{2,36}[:：])(\s+.+)$", clean)
    if m:
        p.text = ""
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
        p.text = clean
        if font_pt:
            p.font.size = Pt(font_pt)
    p.space_after = Pt(5)
    p.line_spacing = 1.12

def add_table(slide, area, root, cfg):
    """Render a native editable academic comparison table (from CSV/TSV or inline headers+rows)."""
    import contextlib, csv
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.dml.color import RGBColor
            from pptx.util import Pt
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    if cfg.get("source_rel"):
        f = source(root, cfg["source_rel"])
        with f.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, delimiter="\t" if f.suffix.lower() == ".tsv" else ",")
            cols = cfg.get("columns") or list(reader.fieldnames or [])
            max_rows = int(cfg.get("max_rows", 8))
            raw_rows = list(reader)[:max_rows]
            headers = [str(c) for c in cols]
            rows = [[str(r.get(c, "")).strip() for c in cols] for r in raw_rows]
    else:
        headers = [str(h) for h in cfg.get("headers", [])]
        rows = [[str(c) for c in row] for row in cfg.get("rows", [])]
    if not headers or not rows:
        raise ValueError("table requires non-empty headers and rows")
    nrows = len(rows) + 1
    ncols = len(headers)
    if any(len(r) != ncols for r in rows):
        raise ValueError("table row width mismatch")
    x, y, w, h = area
    row_h = min(h, int(max(1, nrows) * 420000))
    gf = slide.shapes.add_table(nrows, ncols, x, y, w, row_h)
    gf.name = "Table | " + str(cfg.get("source_rel") or cfg.get("title") or "comparison")
    tbl = gf.table
    col_w = max(1, w // ncols)
    for ci in range(ncols):
        tbl.columns[ci].width = col_w
    body_pt = 11.5 if ncols >= 5 or nrows >= 7 else 12.5
    for ci, htxt in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor(0x1E, 0x3A, 0x5F)
        cell.text_frame.word_wrap = True
        p = cell.text_frame.paragraphs[0]
        p.text = keep_units(htxt)
        p.font.bold = True
        p.font.size = Pt(body_pt)
        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for ri, row in enumerate(rows, 1):
        bg = RGBColor(0xF3, 0xF6, 0xFA) if ri % 2 == 1 else RGBColor(0xFF, 0xFF, 0xFF)
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.text_frame.word_wrap = True
            p = cell.text_frame.paragraphs[0]
            p.text = keep_units(val)
            p.font.size = Pt(body_pt)
            if ci == 0:
                p.font.bold = True
            p.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
    return gf

def add_source_footer(doc, sl, item, idx, total):
    """Write a subtle non-overlapping slide-level source provenance footer on content slides."""
    if item.get("show_source_footer") is False or idx == 1:
        return
    footer = str(item.get("source_footer") or "").strip()
    if not footer:
        ancs = item.get("source_anchors") or []
        parts = []
        for a in ancs[:2]:
            if isinstance(a, dict) and a.get("source_rel"):
                src_n = str(a["source_rel"]).split("/")[-1]
                loc = str(a.get("locator") or "").strip()
                parts.append(f"{src_n} ({loc})" if loc else src_n)
        if parts:
            footer = "Source: " + "; ".join(parts)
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
        if int(ph.placeholder_format.type) == 15 and ph.has_text_frame and not ph.text_frame.text.strip():
            ph.text_frame.text = footer[:120]
            ph.text_frame.paragraphs[0].font.size = Pt(10)
            return
    W, H = doc.slide_width, doc.slide_height
    fx, fy, fw, fh = int(0.055 * W), int(0.925 * H), int(0.89 * W), int(0.048 * H)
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
    p.text = footer[:120]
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
    for p in png_paths[:24]:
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
        draw.rectangle([x, y + hdr, x + im.width - 1, y + hdr + im.height - 1], outline=(148, 163, 184), width=1)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)
    return {"contact_sheet": dest.name, "slides": len(thumbs), "size": list(sheet.size)}

def bounds(s):
    return [int(getattr(s,k) or 0) for k in ("left","top","width","height")]

def catalog(doc):
    return [{"index":i,"layouts":[{"index":j,"name":l.name,"placeholders":[
        dict(idx=s.placeholder_format.idx,kind=str(s.placeholder_format.type),name=s.name,emu=bounds(s))
        for s in l.placeholders]} for j,l in enumerate(m.slide_layouts)]} for i,m in enumerate(doc.slide_masters)]

def objects(slide):
    out = []
    for s in slide.shapes:
        rec = {
            "id": s.shape_id, "name": s.name, "kind": str(s.shape_type), "emu": bounds(s),
            "placeholder": s.placeholder_format.idx if s.is_placeholder else None,
            "text": s.text if s.has_text_frame else "",
            "series": [v.name for v in s.chart.series] if s.has_chart else [],
        }
        if s.has_chart:
            rec["chart_type"] = str(s.chart.chart_type)
            rec["chart_has_legend"] = bool(s.chart.has_legend)
        if s.has_table:
            t = s.table
            rec["table_dims"] = [len(t.rows), len(t.columns)]
            rec["table_merged"] = any(c.is_merge_origin or c.is_spanned for c in t.iter_cells())
        if s.shape_type == 13:
            cr = {side: round(float(getattr(s, "crop_" + side)), 4) for side in ("top", "bottom", "left", "right")}
            if any(abs(v) > 1e-4 for v in cr.values()):
                rec["picture_crop"] = cr
        out.append(rec)
    return out

def select_layout(doc,item,n):
    mi=item.get("master_index",0)
    if type(mi)!=int or not 0<=mi<len(doc.slide_masters):raise ValueError("unknown master")
    layouts=doc.slide_masters[mi].slide_layouts
    li=item.get("layout_index",0 if n==1 or len(layouts)==1 else 1)
    if type(li)!=int or not 0<=li<len(layouts):raise ValueError("unknown layout")
    if item.get("layout_name") and layouts[li].name!=item["layout_name"]:raise ValueError("layout name does not match index")
    return layouts[li],li

def edit_runs(shape,old,new):
    if shape.has_text_frame and old and old not in shape.text and keep_units(old) in shape.text:
        old=keep_units(old)
        new=keep_units(new)
    if not shape.has_text_frame or not old or old==new or not isinstance(new,str) or "\n" in new:
        raise ValueError("invalid text patch")
    hits=[]
    for para in shape.text_frame.paragraphs:
        if old in para.text:hits.append(para)
    if len(hits)!=1 or hits[0].text.count(old)!=1:raise ValueError("phrase absent or ambiguous")
    runs=hits[0].runs
    if "".join(run.text for run in runs)!=hits[0].text:raise ValueError("paragraph includes fields or breaks")
    begin=hits[0].text.index(old)
    end=begin+len(old)
    full=hits[0].text
    if (old[0].isdigit() and begin and (full[begin-1].isdigit() or full[begin-1] in "+−-." or
        re.search(r"\d[eE]$",full[:begin]))) or (old[-1].isdigit() and
        re.match(r"(?:\d|[.,]\d|[eE][+-]?\d)",full[end:])):
        raise ValueError("text patch would change only part of a number; supply the full quantity")
    if (begin and old[0].isascii() and old[0].isalpha() and full[begin-1].isascii() and full[begin-1].isalpha()) or (
        end<len(full) and old[-1].isascii() and old[-1].isalpha() and full[end].isascii() and full[end].isalpha()):
        raise ValueError("text patch splits an identifier or unit; supply the full phrase")
    offset=0
    for run in runs:
        text=run.text
        until=offset+len(text)
        if offset<end and until>begin:
            run.text=text[:max(0,begin-offset)]+(new if offset<=begin<until else "")+text[max(0,end-offset):]
        offset=until

def shape_by_id(slide,key):
    hits=[s for s in slide.shapes if s.shape_id==key]
    if len(hits)!=1:raise ValueError("cannot resolve shape_id "+str(key))
    return hits[0]

def box(doc,values):
    x,y,w,h=values
    if not (0<=x<x+w<=1.00000001 and 0<=y<y+h<=1.00000001):raise ValueError("box must fit slide")
    return tuple(round(a*b) for a,b in zip(values,[doc.slide_width,doc.slide_height]*2))

def slot(slide,index):
    for s in slide.placeholders:
        if s.placeholder_format.idx==index:
            if int(s.placeholder_format.type) in (1,3,13,15,16):raise ValueError("reserved placeholder")
            return s
    raise ValueError("no placeholder idx "+str(index))

def target(doc,slide,item,field,default):
    if item.get(field+"_idx") is not None:
        return tuple(bounds(slot(slide,item[field+"_idx"])))
    return box(doc,item.get(field+"_box",default))

def chart_data(root,cfg):
    import contextlib, sys
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.chart.data import CategoryChartData
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    rows=chart_rows(root,cfg)
    data=CategoryChartData()
    data.categories=rows["labels"]
    for k,v in rows["values"].items():data.add_series(k,v)
    return data,rows

def add_chart(slide,area,root,cfg):
    import contextlib, sys
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
            from pptx.util import Pt
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    data,rows=chart_data(root,cfg)
    typ={"bar":XL_CHART_TYPE.BAR_CLUSTERED,"column":XL_CHART_TYPE.COLUMN_CLUSTERED,"line":XL_CHART_TYPE.LINE_MARKERS}[cfg.get("kind","column")]
    gf=slide.shapes.add_chart(typ,*area,data)
    gf.name="Data | "+rows["source"]
    ch=gf.chart
    ch.has_title=False
    ch.has_legend=len(rows["values"])>1
    if ch.has_legend:
        ch.legend.position=XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout=False
    ch.category_axis.tick_labels.font.size=Pt(14)
    ch.value_axis.tick_labels.font.size=Pt(12)
    if cfg.get("axis_format"):ch.value_axis.tick_labels.number_format=cfg["axis_format"]
    if cfg.get("axis_title"):
        ch.value_axis.has_title=True
        ch.value_axis.axis_title.text_frame.text=cfg["axis_title"]
        ch.value_axis.axis_title.text_frame.paragraphs[0].font.size=Pt(13)
    if min(v for series in rows["values"].values() for v in series)>=0 and cfg.get("kind")!="line":ch.value_axis.minimum_scale=0
    if cfg.get("labels",True):
        plot=ch.plots[0]
        plot.has_data_labels=True
        plot.data_labels.font.size=Pt(15)
        plot.data_labels.number_format=cfg.get("format","General")
        if cfg.get("kind")!="line":plot.data_labels.position=XL_LABEL_POSITION.OUTSIDE_END
    if cfg.get("kind","column")=="column" and cfg.get("labels",True):
        peak=max(x for col in rows["values"].values() for x in col)
        if peak>0:ch.value_axis.maximum_scale=math.ceil(peak*1.22) if peak>=5 else peak*1.22
    return gf

def read_chart(shape):
    ch=shape.chart
    return {"labels":[str(v.label) for v in ch.plots[0].categories],
            "series":[{"name":s.name,"values":list(s.values)} for s in ch.series]}

def patch(slide,item,root):
    records=[]
    for task in item.get("patches",[]):
        obj=shape_by_id(slide,task["shape_id"])
        edit_runs(obj,task["old"],task["new"])
        records.append(dict(task,shape_name=obj.name))
    if item.get("chart"):
        cfg=item["chart"]
        obj=shape_by_id(slide,cfg["shape_id"])
        if not obj.has_chart:raise ValueError("selected object is not a chart")
        old=read_chart(obj)
        if cfg.get("expected_labels")!=old["labels"]:raise ValueError("category precondition failed")
        data,rows=chart_data(root,cfg)
        if len(old["series"])!=len(rows["values"]):raise ValueError("number of chart series changed")
        if rows["labels"]!=old["labels"] and not cfg.get("allow_category_change"):
            raise ValueError("New category order differs. Reconcile the table first.")
        if [a["name"] for a in old["series"]]!=list(rows["values"]) and not cfg.get("allow_series_rename"):
            raise ValueError("Series name, order or unit changed")
        axis=obj.chart.value_axis
        values=[x for col in rows["values"].values() for x in col]
        if axis.minimum_scale is not None and min(values)<axis.minimum_scale:
            if not cfg.get("allow_axis_change"):raise ValueError("Updated data below fixed axis minimum")
            axis.minimum_scale=None
        if axis.maximum_scale is not None and max(values)>axis.maximum_scale:
            if not cfg.get("allow_axis_change"):raise ValueError("Updated data above fixed axis maximum")
            axis.maximum_scale=None
        obj.chart.replace_data(data)
        if cfg.get("allow_axis_change") and "COLUMN_CLUSTERED" in str(obj.chart.chart_type) and obj.chart.value_axis.maximum_scale is not None:
            peak=max(x for col in rows["values"].values() for x in col)
            if peak>0:obj.chart.value_axis.maximum_scale=max(obj.chart.value_axis.maximum_scale,peak*1.22)
        records.append(dict(shape_id=obj.shape_id,before_chart=old,after_chart=read_chart(obj),source=rows))
    return records

def picture(slide,area,blob):
    import contextlib, sys
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    with Image.open(io.BytesIO(blob)) as pic:iw,ih=pic.size
    x,y,w,h=area
    k=min(w/iw,h/ih)
    a,b=round(k*iw),round(k*ih)
    return slide.shapes.add_picture(io.BytesIO(blob),x+(w-a)//2,y+(h-b)//2,a,b)

def migrate(slide,area,root,spec,item):
    import contextlib, sys
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx import Presentation
            from pptx.chart.data import CategoryChartData
            from pptx.util import Pt
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    cfg=item["transfer"]
    old=Presentation(str(source(root,spec["starting_deck_rel"])))
    if not 1<=cfg["slide"]<=len(old.slides):raise ValueError("invalid source slide")
    obj=shape_by_id(old.slides[cfg["slide"]-1],cfg["shape_id"])
    if obj.has_chart:
        if len(obj.chart.plots)!=1:raise ValueError("combo chart needs manual migration")
        data=read_chart(obj)
        if not data["labels"] or any(v is None for s in data["series"] for v in s["values"]):
            raise ValueError("missing chart categories or observations")
        typ=obj.chart.chart_type
        if not any(x in str(typ) for x in ("BAR_CLUSTERED","COLUMN_CLUSTERED","LINE_MARKERS","LINE (","AREA","PIE","DOUGHNUT")):
            raise ValueError("unsupported chart type for transfer")
        native=CategoryChartData()
        native.categories=data["labels"]
        for s in data["series"]:native.add_series(s["name"],s["values"])
        new=slide.shapes.add_chart(typ,*area,native)
        graph=new.chart
        graph.has_title=False
        graph.has_legend=obj.chart.has_legend
        if graph.has_legend:
            graph.legend.position=obj.chart.legend.position
            graph.legend.include_in_layout=obj.chart.legend.include_in_layout
            graph.legend.font.size=Pt(12)
        elif len(data["series"])>1 and not cfg.get("direct_labels"):
            raise ValueError("Check direct labels before transferring a multiseries chart without a legend")
        graph.value_axis.maximum_scale=obj.chart.value_axis.maximum_scale
        graph.value_axis.minimum_scale=obj.chart.value_axis.minimum_scale
        for axis in ("category_axis","value_axis"):
            old_axis,new_axis=getattr(obj.chart,axis),getattr(graph,axis)
            new_axis.tick_labels.font.size=Pt(13)
            if not old_axis.tick_labels.number_format_is_linked:
                new_axis.tick_labels.number_format=old_axis.tick_labels.number_format
            if old_axis.reverse_order:new_axis.reverse_order=True
            if old_axis.has_title:
                new_axis.has_title=True
                new_axis.axis_title.text_frame.text=old_axis.axis_title.text_frame.text
                new_axis.axis_title.text_frame.paragraphs[0].font.size=Pt(13)
        if obj.chart.has_title:graph.chart_title.text_frame.text=obj.chart.chart_title.text_frame.text
        if obj.chart.plots[0].has_data_labels:
            plot=graph.plots[0]
            plot.has_data_labels=True
            plot.data_labels.number_format=obj.chart.plots[0].data_labels.number_format
            plot.data_labels.font.size=Pt(15)
            if obj.chart.plots[0].data_labels.position is not None:plot.data_labels.position=obj.chart.plots[0].data_labels.position
        if read_chart(new)!=data:raise ValueError("chart transfer altered data")
    elif obj.has_table:
        table=obj.table
        new=slide.shapes.add_table(len(table.rows),len(table.columns),*area)
        for i,r in enumerate(table.rows):
            for j,c in enumerate(r.cells):
                if c.is_merge_origin:
                    span_r = max(1, getattr(c, "span_height", 1))
                    span_c = max(1, getattr(c, "span_width", 1))
                    if span_r > 1 or span_c > 1:
                        new.table.cell(i, j).merge(new.table.cell(min(len(table.rows)-1, i+span_r-1), min(len(table.columns)-1, j+span_c-1)))
                if not c.is_spanned:
                    new.table.cell(i,j).text=c.text
    elif obj.shape_type==13:
        crop={side:float(getattr(obj,"crop_"+side)) for side in ("top","bottom","left","right")}
        geom=obj._element.xpath("./p:spPr/a:prstGeom")
        if obj.rotation or obj._element.xpath("./p:spPr/a:xfrm[@flipH='1' or @flipV='1' or @flipH='true' or @flipV='true']") or any(g.get("prst")!="rect" for g in geom):
            raise ValueError("review rotated, flipped or masked picture before transfer")
        if any(v<0 for v in crop.values()) or crop["left"]+crop["right"]>=1 or crop["top"]+crop["bottom"]>=1:
            raise ValueError("source picture has unsupported crop")
        if any(v > 1e-4 for v in crop.values()):
            if not cfg.get("preserve_crop"):raise ValueError("review crop before setting preserve_crop")
            x,y,w,h=area
            scale=min(w/obj.width,h/obj.height)
            a,b=round(obj.width*scale),round(obj.height*scale)
            new=slide.shapes.add_picture(io.BytesIO(obj.image.blob),x+(w-a)//2,y+(h-b)//2,a,b)
            for side,v in crop.items():setattr(new,"crop_"+side,v)
            if new.image.blob!=obj.image.blob or any(abs(getattr(new,"crop_"+side)-v)>1e-5 for side,v in crop.items()):
                raise ValueError("source image or crop changed")
        else:new=picture(slide,area,obj.image.blob)
    else:raise ValueError("transfer supports native simple chart, unmerged table or uncropped picture")
    new.name=f"Source slide {cfg['slide']} object {cfg['shape_id']}"
    return new

def clip_pdf(root,cfg):
    import contextlib
    with contextlib.redirect_stdout(sys.stderr):
        try:import pymupdf as pdf
        except ImportError:import fitz as pdf
    with pdf.open(str(source(root,cfg["source_rel"]))) as doc:
        n=cfg["page"]
        if type(n)!=int or not 1<=n<=len(doc):raise ValueError("unknown PDF page")
        pg=doc[n-1]
        area=pdf.Rect(*cfg["rect_pt"])
        if pg.rotation or area.is_empty or not pg.rect.contains(area):raise ValueError("review rotation or PDF crop")
        scale=min(4,2400/max(area.width,area.height))
        pix=pg.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=area,alpha=False)
        if pix.is_unicolor:raise ValueError("blank crop")
        return pix.tobytes("png")

def render_content(doc,sl,root,spec,item,body,has_body):
    import contextlib, sys
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx.util import Pt
    except ImportError as exc:
        raise RuntimeError("Install the required package for this operation: " + str(exc.name)) from exc
    kind=[k for k in ("chart","table","image_rel","transfer","transfers","pdf_crop") if item.get(k)]
    if len(kind)>1:raise ValueError("conflicting media types")
    if not kind:return
    if has_body:
        if "body_idx" not in item:
            body.left,body.top,body.width,body.height=box(doc,item.get("body_box",[.055,.25,.36,.58]))
        body.text_frame.word_wrap=True
    left=.445 if has_body else .06
    x,y,w,h=target(doc,sl,item,"media",[left,.235,.94-left,.64])
    if min(w,h)<=0:raise ValueError("empty media placeholder")
    caption=item.get("caption")
    ch=round(.065*doc.slide_height) if caption else 0
    area=(x,y,w,h-ch)
    if kind[0]=="image_rel":picture(sl,area,source(root,item["image_rel"]).read_bytes())
    if kind[0]=="pdf_crop":picture(sl,area,clip_pdf(root,item["pdf_crop"]))
    if kind[0]=="chart":add_chart(sl,area,root,item["chart"])
    if kind[0]=="table":add_table(sl,area,root,item["table"])
    if kind[0]=="transfer":migrate(sl,area,root,spec,item)
    if kind[0]=="transfers":
        tlist = item["transfers"]
        if not isinstance(tlist, list) or not tlist:
            raise ValueError("transfers must be non-empty list")
        gap = int(0.02 * doc.slide_width)
        sub_w = max(1, (w - gap * (len(tlist) - 1)) // len(tlist))
        for ti, tcfg in enumerate(tlist):
            sub_area = (x + ti * (sub_w + gap), y, sub_w, h - ch)
            migrate(sl, sub_area, root, spec, {"transfer": tcfg})
    if caption:
        obj=sl.shapes.add_textbox(x,y+h-ch,w,ch)
        obj.name="Figure caption"
        obj.text_frame.text=caption
        obj.text_frame.word_wrap=True
        obj.text_frame.paragraphs[0].font.size=Pt(13)

def snapshot(slide):
    tokens=[slide._element.xml]
    if slide.has_notes_slide:tokens.append(slide.notes_slide._element.xml)
    for obj in slide.shapes:
        if obj.has_chart:tokens.append(str(read_chart(obj)))
        if obj.shape_type==13:tokens.append(hashlib.sha256(obj.image.blob).hexdigest())
    return hashlib.sha256("\n".join(tokens).encode()).hexdigest()

def inspect_page(slide,entry,page,issues,n,root):
    active=[]
    charts=[]
    for sh in slide.shapes:
        if sh.has_chart:charts.append(read_chart(sh))
        if sh.has_chart or sh.has_table or sh.shape_type==13 or (sh.has_text_frame and sh.text.strip()):
            active.append(sh)
    page["picture_crops"]=[dict(shape_id=sh.shape_id,sha256=hashlib.sha256(sh.image.blob).hexdigest(),
        crop={k:float(getattr(sh,"crop_"+k)) for k in ("left","right","top","bottom")}) for sh in active if sh.shape_type==13]
    page["charts"]=charts
    page["table_count"]=sum(1 for sh in active if sh.has_table)
    page["shape_ids"]=[sh.shape_id for sh in active]
    page["visible_text"]=[sh.text for sh in active if sh.has_text_frame and sh.text.strip()]
    page["notes"]=slide.notes_slide.notes_text_frame.text if slide.has_notes_slide and slide.notes_slide.notes_text_frame else ""
    exp_notes = format_speaker_notes(entry.get("speaker_notes"))
    if exp_notes and not entry.get("keep_notes") and norm(page["notes"])!=norm(exp_notes):issues.append(f"p{n}: notes changed")
    if entry.get("pdf_crop") and not page["figures"]:issues.append(f"p{n}: missing PDF crop")
    if entry.get("chart"):
        data=chart_rows(root,entry["chart"])
        expected={"labels":data["labels"],"series":[dict(name=k,values=v) for k,v in data["values"].items()]}
        if expected not in charts:issues.append(f"p{n}: chart differs from CSV")
    if entry.get("transfer") and not any(sh.name==f"Source slide {entry['transfer']['slide']} object {entry['transfer']['shape_id']}" for sh in active):
        issues.append(f"p{n}: missing transferred object")
    for tcfg in entry.get("transfers") or []:
        if not any(sh.name==f"Source slide {tcfg['slide']} object {tcfg['shape_id']}" for sh in active):
            issues.append(f"p{n}: missing transferred object {tcfg['shape_id']}")
    for k,sh in enumerate(active):
        x,y,w,h=bounds(sh)
        for other in active[:k]:
            a,b,c,d=bounds(other)
            area=max(0,min(x+w,a+c)-max(x,a))*max(0,min(y+h,b+d)-max(y,b))
            if area>.045*max(1,min(w*h,c*d)):
                page.setdefault("overlap_candidates",[]).append([other.name,sh.name])
    for txt in entry.get("bullets",[]):
        if norm(txt) not in norm(" ".join(page["visible_text"])):issues.append(f"p{n}: body text missing")

def pdf_check(pg,page,n,issues):
    import unicodedata
    def compact(t):return re.sub(r"\s+","",unicodedata.normalize("NFKC",t)).replace("−","-").replace("\u00ad","")
    visible=compact(pg.get_text())
    page["pdf_fonts"]=sorted({s[3] for s in pg.get_fonts()})
    page["pdf_text_check"]=True
    if "\ufffd" in visible or any(c[1]==0 and c[0]>32 for run in getattr(pg,"get_texttrace",lambda:[])() for c in run["chars"]):
        issues.append(f"p{n}: missing glyph in PDF")
    if hasattr(pg,"rect"):
        runs=[s for blk in pg.get_text("dict",flags=0)["blocks"] for ln in blk.get("lines",[]) for s in ln["spans"] if s["text"].strip()]
        page["min_text_pt"]=round(min((s["size"] for s in runs),default=0),2)
        page["rendered_text_runs"]=len(runs)
        if any(s["bbox"][0]<-1 or s["bbox"][1]<-1 or s["bbox"][2]>pg.rect.width+1 or s["bbox"][3]>pg.rect.height+1 for s in runs):
            issues.append(f"p{n}: text extends beyond the PDF page")
    missing=[t[:90] for line in page["visible_text"] for t in line.splitlines() if compact(t) not in visible]
    if missing:
        page["review_text"]=missing
        issues.append(f"p{n}: PDF text mismatch; check clipping, font or reading order")


def fixfit_slides(pptx_path, page_numbers, pass_idx=1):
    """Targeted PDF-overflow auto-repair: shrink overflowing slide body font/line-spacing while obeying floors."""
    import contextlib
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from pptx import Presentation
            from pptx.enum.text import MSO_AUTO_SIZE
            from pptx.util import Pt
    except ImportError:
        return []
    prs = Presentation(str(pptx_path))
    repairs = []
    scale = 0.86
    min_body = 12.0 if pass_idx == 1 else 11.0
    min_title = 20.0 if pass_idx == 1 else 18.0
    for pnum in sorted(set(page_numbers)):
        if not (1 <= pnum <= len(prs.slides)):
            continue
        sl = prs.slides[pnum - 1]
        title_sh = sl.shapes.title
        adjusted = 0
        for sh in sl.shapes:
            if not sh.has_text_frame or not sh.text.strip():
                continue
            tf = sh.text_frame
            tf.word_wrap = True
            if pass_idx >= 2:
                try:
                    tf.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
                except Exception:
                    pass
            is_title = (title_sh is not None and sh.shape_id == title_sh.shape_id)
            floor_pt = min_title if is_title else min_body
            default_pt = 24.0 if is_title else 16.0
            for para in tf.paragraphs:
                if not para.text.strip():
                    continue
                if not is_title:
                    para.line_spacing = 1.05 if pass_idx == 1 else 1.0
                    para.space_after = Pt(4 if pass_idx == 1 else 2)
                if para.runs:
                    for run in para.runs:
                        cur = run.font.size.pt if run.font.size is not None else (para.font.size.pt if para.font.size is not None else default_pt)
                        if cur > floor_pt + 0.1:
                            run.font.size = Pt(max(floor_pt, round(cur * scale, 1)))
                            adjusted += 1
                else:
                    cur = para.font.size.pt if para.font.size is not None else default_pt
                    if cur > floor_pt + 0.1:
                        para.font.size = Pt(max(floor_pt, round(cur * scale, 1)))
                        adjusted += 1
        if adjusted:
            repairs.append({"slide": pnum, "pass": pass_idx, "runs_adjusted": adjusted, "floor_pt": min_body})
    if repairs:
        prs.save(str(pptx_path))
    return repairs


