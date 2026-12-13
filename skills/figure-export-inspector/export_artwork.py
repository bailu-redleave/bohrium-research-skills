"""Render a trusted make_figure() and independently reopen the finished artifact."""
import sys
sys.dont_write_bytecode=True
import argparse, contextlib, hashlib, io, json, math, re, runpy, shutil, subprocess, warnings
from pathlib import Path

def write(p,x):
    p.write_bytes((json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode())

def normalize(x):
    return re.sub('[^a-z0-9]','',str(x).lower())

def strict(path):
    def unique(items):
        out={}
        for k,v in items:
            if k in out: raise ValueError("duplicate key "+k)
            out[k]=v
        return out
    def bad(value): raise ValueError("not finite: "+value)
    return json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique,parse_constant=bad)

def config(d):
    aliases={"physical_width_mm":"width_mm","physical_height_mm":"height_mm","dpi_min":"min_dpi",
       "max_size_bytes":"max_file_size_bytes","max_bytes":"max_file_size_bytes","max_size_kb":"max_file_size_kb",
       "max_file_mb":"max_file_size_mb","min_size_bytes":"min_file_size_bytes","min_size_kb":"min_file_size_kb",
       "min_size_mb":"min_file_size_mb","font_min_pt":"min_font_pt","require_embedded_fonts":"embed_fonts",
       "require_vector":"vector","min_stroke_width_pt":"min_line_width_pt","min_line_pt":"min_line_width_pt",
       "color_model":"color_mode","colour_mode":"color_mode","colorspace":"color_mode","colorspace_mode":"color_mode",
       "resolution_dpi":"dpi","color_space":"color_mode","allow_alpha":"allow_transparency","alpha_channel":"allow_transparency",
       "min_linewidth_pt":"min_line_width_pt","line_width_min_pt":"min_line_width_pt","font_embedding":"embed_fonts",
       "fonts_embedded":"embed_fonts","vector_required":"vector","preserve_vector":"vector",
       "tiff_compression":"compression","transparency":"transparent","max_size_mb":"max_file_size_mb",
       "min_resolution_dpi":"min_dpi","min_width_pixels":"min_width_px","min_height_pixels":"min_height_px",
       "bits_per_sample":"bit_depth","file_format":"format","filename":"file_name","resolution":"dpi",
       "mode":"color_mode","min_font_size_pt":"min_font_pt","page_count":"pages","max_pages":"max_pages"}
    out={}
    def put(k,v):
        if k in out and (type(out[k])!=type(v) or out[k]!=v):raise ValueError("conflicting requirements: "+k)
        out[k]=v
    for k,v in d.items():
        if isinstance(v,dict) and "required" not in v and "value" not in v:
            for sub,val in config(v).items():put(sub,val)
            continue
        if isinstance(v,dict):
            if "value" in v and "required" in v and isinstance(v["required"],bool):
                if not v["required"]:continue
                v=v["value"]
            else:v=v.get("required",v.get("value"))
        k=k.lower().strip()
        if k in ("width_in","height_in","width_cm","height_cm","width_inches","height_inches"):
            v=float(v)*(10 if k.endswith("_cm") else 25.4)
            k=k.split("_")[0]+"_mm"
        if k in ("size_mm","size_cm","size_in") and isinstance(v,list) and len(v)==2:
            mul = 1.0 if k=="size_mm" else (10.0 if k=="size_cm" else 25.4)
            put("width_mm",float(v[0])*mul)
            put("height_mm",float(v[1])*mul)
            continue
        if k in ("flatten_transparency","flatten_alpha") and isinstance(v,bool):
            put("transparent", not v)
            continue

        put(aliases.get(k,k),v)
    return out

def sample(im,preview=None):
    try:
        import contextlib as _ctx, sys as _sys
        with _ctx.redirect_stdout(_sys.stderr):
            from PIL import Image, ImageChops
    except ImportError as exc:
        raise RuntimeError('Missing rendering dependency: '+str(exc.name)) from exc
    img=im.convert("RGBA")
    white=Image.new("RGB",img.size,"white")
    white.paste(img,mask=img.getchannel("A"))
    if preview:
        thumb=white.copy()
        thumb.thumbnail((1800,1800))
        thumb.save(preview,format="PNG")
    # Only a warning when ink touches the frame. Full-bleed material can be intentional.
    mask=ImageChops.difference(white,Image.new("RGB",white.size,white.getpixel((0,0)))).convert("L")
    box=mask.point(lambda v:255 if v>16 else 0).getbbox()
    margins=[box[0],box[1],white.width-box[2],white.height-box[3]] if box else []
    return dict(nonblank=any(a!=b for a,b in white.getextrema()),render_px=list(white.size),
        ink_margins_px=margins,edge_contact=bool(margins and min(margins)==0))

def read_image(path,preview=None):
    try:
        import contextlib as _ctx, sys as _sys
        with _ctx.redirect_stdout(_sys.stderr):
            from PIL import Image,ImageChops
    except ImportError as exc:
        raise RuntimeError('Missing rendering dependency: '+str(exc.name)) from exc
    with Image.open(path) as im:
        im.load()
        x,y=[float(v) if v else None for v in im.info.get("dpi",(None,None))]
        return dict(format=im.format,width_px=im.width,height_px=im.height,dpi=x if x==y else None,
             dpi_xy=[x,y],width_mm=im.width*25.4/x if x else None,height_mm=im.height*25.4/y if y else None,
             color_mode=im.mode,compression=im.info.get("compression"),transparent=("A" in im.getbands() and im.getchannel("A").getextrema()[0]<255),
             bit_depth=min(im.tag_v2.get(258,(1,))),channels=len(im.getbands()),pages=im.n_frames,vector=False,readable=True,**sample(im,preview))

def _image_dpi(image):
    # Matrix columns are displayed axis vectors of the unit image in page points.
    import math
    a,b,c,d,_,_=image["transform"]
    u,v=math.hypot(a,b),math.hypot(c,d)
    if not u or not v or a*d==b*c:raise ValueError("degenerate PDF placement")
    return min(72*image["width"]/u,72*image["height"]/v)


def read_pdf(path,preview=None):
    try:
        import contextlib as _ctx, sys as _sys
        with _ctx.redirect_stdout(_sys.stderr):
            from PIL import Image
    except ImportError as exc:
        raise RuntimeError('Missing rendering dependency: '+str(exc.name)) from exc
    with contextlib.redirect_stdout(sys.stderr):
        try:import pymupdf as pdf
        except ImportError:import fitz as pdf
    with pdf.open(str(path)) as doc:
        pg=doc[0]
        rect=pg.rect
        pix=pg.get_pixmap(matrix=pdf.Matrix(1.5,1.5),alpha=False)
        drawings=pg.get_drawings()
        widths=[x["width"] for x in drawings if x.get("width") and x.get("color")]
        spans=[sp for block in pg.get_text("dict",flags=0)["blocks"] for l in block.get("lines",[]) for sp in l["spans"]]
        fonts=pg.get_fonts()
        embed=[bool(doc.extract_font(f[0])[-1]) for f in fonts]
        images=pg.get_image_info()
        dpis=[_image_dpi(i) for i in images if i["width"] and i["height"]]
        data=path.read_bytes()
        # A graphics-state dictionary can define zero stroke opacity even when only fill is painted.
        # Check actual marks and the unflattened page instead of interpreting dormant resources.
        rgba=pg.get_pixmap(matrix=pdf.Matrix(1,1),alpha=True)
        alpha=Image.frombytes("RGBA",(rgba.width,rgba.height),rgba.samples).getchannel("A")
        # Round raster extends beyond a fractional PDF page by less than a pixel on right/bottom.
        interior=alpha.crop((0,0,max(1,math.floor(rect.width)),max(1,math.floor(rect.height))))
        unpainted=interior.getextrema()[0]<255
        translucent=any(0<mark.get(prop,1)<.99999 for mark in drawings
                        for prop,key in (("stroke_opacity","color"),("fill_opacity","fill"))
                        if mark.get(key) is not None and mark.get(prop) is not None)
        translucent=translucent or any(0<run.get("opacity",1)<.99999 for run in pg.get_texttrace())
        mask=any(item[1]>0 for item in pg.get_images())
        opaque=not (unpainted or translucent or mask)
        modes=set(re.findall(rb'/Device(RGB|CMYK|Gray)\b',data))
        ops=pg.read_contents()
        if re.search(rb"\s(?:rg|RG)\b",ops):modes.add(b"RGB")
        if re.search(rb"\s(?:k|K)\b",ops):modes.add(b"CMYK")
        if len(modes)>1:modes.discard(b"Gray")
        mode=next(iter(modes)).decode() if len(modes)==1 else None
        visible_text=pg.get_text()
        missing_glyphs="\ufffd" in visible_text or any(ch[1]==0 for run in pg.get_texttrace() for ch in run["chars"] if ch[0]>32)
        
        return dict(format="PDF",width_mm=rect.width*25.4/72,height_mm=rect.height*25.4/72,
               vector=any(x.get("items") and (x.get("color") is not None or x.get("rect")!=rect) for x in drawings),embed_fonts=all(embed) if fonts else None,fonts=[x[3] for x in fonts],
               min_line_width_pt=min(widths,default=None),min_font_pt=min((s['size'] for s in spans),default=None),
               no_missing_glyphs=not missing_glyphs,transparent=not opaque,alpha_evidence=dict(unpainted=unpainted,translucent_marks=translucent,image_mask=mask),embedded_image_count=len(images),dpi=min(dpis,default=None),color_mode=mode,
               text=pg.get_text().strip(),pages=len(doc),readable=True,**sample(Image.frombytes("RGB",(pix.width,pix.height),pix.samples),preview))

def read_eps(path,preview=None):
    txt=path.read_bytes().decode('latin1')
    box=re.search(r'^%%(?:HiRes)?BoundingBox:\s*([+-]?[\d.]+\s+[+-]?[\d.]+\s+[+-]?[\d.]+\s+[+-]?[\d.]+)',txt,re.M)
    high=re.search(r'^%%HiResBoundingBox: *([^\r\n]+)',txt,re.M)
    x,y,r,t=map(float,(high or box)[1].split())
    widths=[float(v) for v in re.findall(r'(?m)^([\d.]+) setlinewidth',txt) if float(v)>0]
    used=re.findall(r"/([\w.+-]+)\s+[\d.]+\s+selectfont",txt)
    sizes=[float(x) for x in re.findall(r"/[\w.+-]+\s+([\d.]+)\s+selectfont",txt)]
    embedded=set()
    for block in txt.split("definefont")[:-1]:
        matches=re.findall(r"/FontName\s+/([^\s]+)\s+def",block)
        if matches and re.search(r"/FontType\s+42\s+def",block) and re.search(r"/sfnts\s*\[\s*<[A-Fa-f0-9]{24}",block):
            embedded.add(matches[-1])
    fonts=sorted(set(used))
    gs=shutil.which('gs') or shutil.which('gswin64c')
    eps_cm = "CMYK" if "setcmykcolor" in txt else ("RGB" if "setrgbcolor" in txt else ("Gray" if "setgray" in txt else None))
    ps_strings = re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:show|ashow|widthshow|kshow)", txt)
    eps_text = "\n".join(s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\") for s in ps_strings).strip()
    m=dict(format="EPS" if 'EPSF' in txt[:80] else 'PS',width_mm=(r-x)*25.4/72,height_mm=(t-y)*25.4/72,
        vector=bool(re.search(r'(?m)^[\d .-]+ (?:l|lineto)\s*$',txt)),fonts=fonts,
        embed_fonts=set(fonts)<=embedded if fonts else None,embedded_font_names=sorted(embedded),min_font_pt=min(sizes,default=None),transparent=False,
        color_mode=eps_cm,min_line_width_pt=min(widths,default=None),text=eps_text,pages=1,
        readable=None,nonblank=None)
    if gs:
        run=subprocess.run([gs,'-dSAFER','-dBATCH','-dNOPAUSE','-dEPSCrop','-sDEVICE=png16m','-r120','-sOutputFile=-','-q',str(path)],capture_output=True,timeout=50)
        m["renderer"]="Ghostscript"
        if run.returncode==0 and run.stdout.startswith(b"\x89PNG"):
            try:
                import contextlib as _ctx, sys as _sys
                with _ctx.redirect_stdout(_sys.stderr):
                    from PIL import Image
            except ImportError as exc:
                raise RuntimeError('Missing rendering dependency: '+str(exc.name)) from exc
            with Image.open(io.BytesIO(run.stdout)) as im:m.update(readable=True,**sample(im,preview))
        else:m.update(readable=False,diagnostic=run.stderr.decode(errors="replace")[:350])
    else:
        m["diagnostic"]="Ghostscript not found. Make gs or gswin64c available on PATH and repeat the EPS render."
    return m

def check(k,req,obs):
    if obs is None or req is None:return False
    if k=="allow_transparency" and req is True:return isinstance(obs,bool)
    if isinstance(req,bool):return obs is req
    if k=="required_text":
        def found(t):
            t=" ".join(str(t).split())
            if not t:return False
            # Preserve sign, decimal and token boundaries; never join distant labels.
            q=r"[ \t]*".join(re.escape(v) for v in t.split(" "))
            left=r"(?<![A-Za-z0-9_])" if t[0].isascii() and t[0].isalnum() else ""
            if t[0].isdigit():left+=r"(?<![+−.\-])"
            right=r"(?![A-Za-z0-9_])" if t[-1].isascii() and t[-1].isalnum() else ""
            if t[-1].isdigit():right+=r"(?![.]\d)"
            return any(re.search(left+q+right,line) for line in str(obs).splitlines())
        return bool(req) and all(found(v) for v in (req if isinstance(req,list) else [req]))
    if k=="font_family":
        def family(s):return re.sub(r"[- ]?(?:regular|bolditalic|bold|italic|oblique)$","",str(s).lower()).replace(" ","")
        allowed=[family(v) for v in (req if isinstance(req,list) else [req])]
        return bool(obs) and all(family(v) in allowed for v in (obs if isinstance(obs,list) else [obs]))
    if isinstance(req,list):return any(check(k,v,obs) for v in req)
    if isinstance(obs,(int,float)) and not isinstance(obs,bool):
        try:v=float(req)
        except (ValueError,TypeError):return False
        if k.startswith("min_"):return obs>=v-1e-5
        if k.startswith("max_"):return obs<=v
        return bool(abs(obs-v)<=(0.15 if k.endswith("_mm") else 0.01))
    if k=="file_name":return obs==req
    def token(s):
        a=normalize(s)
        return {"tif":"tiff","tifflzw":"lzw","tiffadobedeflate":"deflate","gray":"l","grayscale":"l","grey":"l","uncompressed":"raw","none":"raw"}.get(a,a)
    return token(obs)==token(req)

def export(c,src,out,preview=None):
    try:
        import contextlib as _ctx, sys as _sys
        with _ctx.redirect_stdout(_sys.stderr):
            import matplotlib as mpl
    except ImportError as exc:
        raise RuntimeError('Missing rendering dependency: '+str(exc.name)) from exc
    mpl.use("Agg")
    try:
        import contextlib as _ctx, sys as _sys
        with _ctx.redirect_stdout(_sys.stderr):
            import matplotlib.pyplot as plt
            from matplotlib.lines import Line2D
            from matplotlib.text import Text
            from PIL import Image
    except ImportError as exc:
        raise RuntimeError('Missing rendering dependency: '+str(exc.name)) from exc
    name=c["file_name"]
    if Path(name).name!=name or '/' in name or '\\' in name:raise ValueError("file_name must be a basename")
    fmt={".tiff":"TIFF",".tif":"TIFF",".pdf":"PDF",".eps":"EPS"}[Path(name).suffix.lower()]
    dest=out/name
    if fmt=="TIFF" and "dpi" not in c and "min_dpi" not in c:
        rates=[float(c[a+"_px"])*25.4/float(c[a+"_mm"]) for a in ("width","height") if c.get(a+"_px") and c.get(a+"_mm")]
        if rates:
            possible=[d for d in range(max(1,round(max(rates))-2),round(max(rates))+3)
                      if all(round(c[a+"_mm"]*d/25.4)==c[a+"_px"] for a in ("width","height") if c.get(a+"_px") and c.get(a+"_mm"))]
            if not possible:raise ValueError("Conflicting physical and pixel dimensions")
            c["dpi"]=min(possible,key=lambda d:abs(d-sum(rates)/len(rates)))
    dpi=int(c.get("dpi",c.get("min_dpi",300)))
    sys.path.insert(0,str(src.resolve().parent))
    try:fig=runpy.run_path(str(src.resolve()))["make_figure"]()
    finally:sys.path.pop(0)
    if c.get("width_px") and not c.get("width_mm"):c["width_mm"]=float(c["width_px"])/dpi*25.4
    if c.get("height_px") and not c.get("height_mm"):c["height_mm"]=float(c["height_px"])/dpi*25.4
    w=float(c.get("width_mm",fig.get_figwidth()*25.4))
    h=float(c.get("height_mm",fig.get_figheight()*25.4))
    if min(w,h,dpi)<=0:raise ValueError("non-positive dimensions")
    if fmt=="TIFF":
        w,h=[(round(n/25.4*dpi)+0.001)*25.4/dpi for n in (w,h)]
    fig.set_size_inches(w/25.4,h/25.4,forward=True)
    fig.canvas.draw()
    for line in fig.findobj(Line2D):
        if line.get_linewidth()>0:line.set_linewidth(max(line.get_linewidth(),float(c.get("min_line_width_pt",0))))
    for ax in fig.axes:
        for sp in ax.spines.values():sp.set_linewidth(max(sp.get_linewidth(),float(c.get('min_line_width_pt',0))))
        if c.get("min_line_width_pt"):ax.tick_params(which="both",width=float(c["min_line_width_pt"]))
    for txt in fig.findobj(Text):
        if c.get("font_family"):txt.set_fontfamily(c["font_family"])
        if c.get("min_font_pt"):txt.set_fontsize(max(txt.get_fontsize(),float(c["min_font_pt"])))
    if not fig.get_layout_engine():fig.tight_layout(pad=0.9)
    fig.canvas.draw()
    frame=fig.bbox_inches
    extent=fig.get_tightbbox(fig.canvas.get_renderer())
    inside=extent.x0>=-0.005 and extent.y0>=-0.005 and extent.x1<=frame.x1+.005 and extent.y1<=frame.y1+.005
    for _pass in range(2):
        if inside or not fig.axes:
            break
        # Gentle multi-pass inward subplot margin adjustment to rescue slightly clipped labels without altering physical size
        try:
            sp_par = fig.subplotpars
            dl = max(0.0, -extent.x0 / max(frame.width, 1e-6)) + 0.015
            dr = max(0.0, (extent.x1 - frame.x1) / max(frame.width, 1e-6)) + 0.015
            db = max(0.0, -extent.y0 / max(frame.height, 1e-6)) + 0.015
            dt = max(0.0, (extent.y1 - frame.y1) / max(frame.height, 1e-6)) + 0.015
            nl, nr = min(0.44, sp_par.left + dl), max(0.56, sp_par.right - dr)
            nb, nt = min(0.44, sp_par.bottom + db), max(0.56, sp_par.top - dt)
            if nl < nr - 0.14 and nb < nt - 0.14:
                fig.subplots_adjust(left=nl, right=nr, bottom=nb, top=nt)
                fig.canvas.draw()
                extent = fig.get_tightbbox(fig.canvas.get_renderer())
                inside = extent.x0>=-0.005 and extent.y0>=-0.005 and extent.x1<=frame.x1+.005 and extent.y1<=frame.y1+.005
            else:
                break
        except Exception:
            break
    mpl.rcParams.update({"pdf.fonttype":42,"ps.fonttype":42,"savefig.bbox":None,"pdf.use14corefonts":False,"ps.useafm":False})
    transparent=c.get("transparent",False) is True
    # Record effective sampling of the *source* pixels before the renderer resamples.
    source_dpi=[]
    for ax in fig.axes:
        for item in ax.images:
            ny,nx=item.get_array().shape[:2]
            bbox=item.get_window_extent()
            if min(bbox.width,bbox.height)>0:
                source_dpi.append(round(float(min(nx*fig.dpi/bbox.width,ny*fig.dpi/bbox.height)),4))
    kw=dict(dpi=dpi,transparent=transparent,facecolor="none" if transparent else "white")
    if fmt=="TIFF":
        b=io.BytesIO()
        fig.savefig(b,format="png",**kw)
        b.seek(0)
        mode=str(c.get("color_mode","RGBA" if transparent else "RGB")).upper()
        mode={"GRAY":"L","GREYSCALE":"L","GRAYSCALE":"L"}.get(mode,mode)
        compression={"lzw":"tiff_lzw","tifflzw":"tiff_lzw","deflate":"tiff_adobe_deflate","zip":"tiff_adobe_deflate","none":"raw","raw":"raw","uncompressed":"raw","packbits":"packbits"}.get(normalize(c.get("compression","lzw")),"tiff_lzw")
        Image.open(b).convert(mode).save(dest,format="TIFF",dpi=(dpi,dpi),compression=compression)
    else:
        fig.savefig(dest,format=fmt.lower(),**kw)
        # Optional Ghostscript color-space conversion when PDF explicitly requests CMYK or Gray
        if fmt=="PDF" and str(c.get("color_mode","")).upper() in ("CMYK","GRAY","GRAYSCALE"):
            gs=shutil.which("gs") or shutil.which("gswin64c")
            if gs:
                target_cs="CMYK" if str(c["color_mode"]).upper()=="CMYK" else "Gray"
                tmp_pdf=dest.with_suffix(".pre_cs.pdf")
                dest.replace(tmp_pdf)
                gs_cmd=[gs,"-dSAFER","-dBATCH","-dNOPAUSE","-q","-sDEVICE=pdfwrite",f"-sColorConversionStrategy={target_cs}",f"-sProcessColorModel=Device{target_cs}",f"-sOutputFile={dest}",str(tmp_pdf)]
                gr=subprocess.run(gs_cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=60)
                if gr.returncode==0 and dest.is_file() and dest.stat().st_size>0:
                    tmp_pdf.unlink(missing_ok=True)
                else:
                    tmp_pdf.replace(dest)
    plt.close(fig)
    m={"TIFF":read_image,"PDF":read_pdf,"EPS":read_eps}[fmt](dest,preview)
    m["native_image_dpi"]=source_dpi
    if source_dpi:m["min_native_dpi"]=min(source_dpi)
    if m.get("fonts"):
        families=sorted(set(re.sub(r"-\d+$","",v.split("+")[-1]) for v in m["fonts"]))
        m["font_families"]=families
        m["font_family"]=families[0] if len(families)==1 else families
    if c.get("full_bleed") is True:m["full_bleed"]=m.get("edge_contact")
    if "allow_transparency" in c and isinstance(m.get("transparent"),bool):
        m["allow_transparency"]=m["transparent"]
    if fmt=="TIFF" and normalize(c.get("compression",""))=="zip":c["compression"]="deflate"
    size=dest.stat().st_size
    if fmt=="PDF":
        c["no_missing_glyphs"]=True
        if "required_text" in c:m["required_text"]=m.get("text","")
    elif fmt=="EPS" and "required_text" in c and m.get("text"):
        m["required_text"]=m.get("text","")
    for key in ("width_px","height_px","width_mm","height_mm","dpi","file_size_bytes","pages"):
        for prefix in ("min_","max_"):
            k=prefix+key
            if k in c:m[k]=size if key=="file_size_bytes" else m.get(key)
    m.update(file_name=dest.name,max_file_size_mb=size/1e6,max_file_size_kb=size/1000,max_file_size_bytes=size,
             min_file_size_mb=size/1e6,min_file_size_kb=size/1000,min_file_size_bytes=size,
             min_dpi=m.get("dpi"),bytes=size,sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),
             layout_inside_canvas=bool(inside),external_software_verified=False)
    return m

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("requirements","script","output"):ap.add_argument(k,type=Path)
    ap.add_argument("--preview",type=Path,help="PNG read from exported file, e.g. /app/work/reopened.png")
    a=ap.parse_args()
    out=a.output
    out.mkdir(exist_ok=True,parents=True)
    result={"status":"partial","preflight":"preflight.json"}
    write(out/'result.json',result)
    case_data={}
    try:
        for case in [a.requirements.parent/'case.json',Path('/input/case.json')]:
            if case.is_file():
                case_data=strict(case)
                if "case_id" in case_data:result["case_id"]=case_data["case_id"]
                break
        c=config(strict(a.requirements))
        if a.preview:
            if a.preview.suffix.lower()!=".png":raise ValueError("preview extension must be .png")
            a.preview.parent.mkdir(exist_ok=True,parents=True)
        with warnings.catch_warnings(record=True) as history:
            warnings.simplefilter("always")
            m=export(c,a.script,out,a.preview)
        alerts=sorted({str(w.message) for w in history if re.search('glyph|layout|clipp',str(w.message),re.I)})
        if m.get("diagnostic"):alerts.append(m["diagnostic"])
        m['no_render_warning']=not alerts
        if m.get("native_image_dpi") and ("min_dpi" in c or "dpi" in c):
            c.setdefault("min_native_dpi",c.get("min_dpi",c.get("dpi")))
        if m.get("edge_contact"):alerts.append("Ink touches edge; inspect rendered preview for clipping or intentional bleed.")
        c.update(readable=True,nonblank=True,layout_inside_canvas=True,no_render_warning=True)
        checks={k:{"required":v,"measured":m.get(k),"pass":bool(check(k,v,m.get(k)))} for k,v in c.items() if k not in ("case_id","description","notes","instructions")}
        if m.get("edge_contact") and not c.get("full_bleed"):
            checks["edge_review"]={"required":"clear margins","measured":m["ink_margins_px"],"pass":False}
        report={"checks":checks,"all_pass":all(x['pass'] for x in checks.values()),"measurements":m,"warnings":alerts}
        result.update(artwork=m["file_name"],status="completed" if report["all_pass"] else "partial",uncertainty=[k for k,v in checks.items() if not v["pass"]])
    except Exception as exc:
        report={"checks":{},"all_pass":False,"error":str(exc)}
        result.update(uncertainty=[str(exc)])
    result["all_pass"]=report["all_pass"]
    contract=case_data.get("output_contract",{}) if isinstance(case_data,dict) else {}
    fields=contract.get("properties",contract) if isinstance(contract,dict) else contract
    if isinstance(fields,(dict,list)):
        for k in fields:
            if not isinstance(k,str) or k in result: continue
            if k in ("figure","file_name","exported_file","output_file","artwork_file","figure_file"):result[k]=result.get("artwork")
            elif k in ("preflight_report","report","preflight_file","preflight_json"):result[k]="preflight.json"
            elif isinstance(fields,dict) and isinstance(fields.get(k),dict) and fields[k].get("type")=="path":
                pv=fields[k].get("value")
                result[k]=pv if (isinstance(pv,str) and (out/pv).is_file()) else (result.get("artwork") if "fig" in k.lower() or "art" in k.lower() else "preflight.json")
            elif k in ("artifacts","files"):result[k]=[x for x in [result.get("artwork"),"preflight.json"] if x]
            elif k=="checks":result[k]=report["checks"]
            elif k in ("sources","inputs"):result[k]=[a.requirements.name,a.script.name]
            elif k in ("issues","errors","exceptions"):result[k]=result.get("uncertainty",[])
            elif k=="summary":result[k]="Checks passed" if report["all_pass"] else "Inspect preflight.json"
            elif k not in ("notes","instructions","required","additionalProperties","type"):
                result[k]=None
                if isinstance(fields,list) or k in contract.get("required",[]) or (isinstance(fields[k],dict) and fields[k].get("required")):
                    result["status"]="partial"
                    result.setdefault("uncertainty",[]).append("Supply contract field: "+k)
        if isinstance(contract,dict) and contract.get("additionalProperties") is False:
            result={k:v for k,v in result.items() if k in fields or k=="case_id"}
    write(out/'preflight.json',report)
    write(out/'result.json',result)
    print(json.dumps(result,ensure_ascii=False))
    return 1 if report.get("error") else 0

if __name__=="__main__":sys.exit(main())
