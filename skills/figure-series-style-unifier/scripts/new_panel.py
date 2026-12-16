"""Compose an explicitly requested linear panel from supplied objects. Never infer an edge."""
from pathlib import Path
import sys, math, re, tempfile, json, xml.etree.ElementTree as ET
sys.dont_write_bytecode=True

def plan_issues(plan):
    if not isinstance(plan,dict):
        return ["Provide a panel object with file, axis, nodes and edges."]
    problems=[]
    filename=plan.get("file","")
    if not isinstance(filename,str) or not re.fullmatch(r"[\w][\w.-]{0,88}\.svg",filename):
        problems.append("Choose a plain .svg output filename.")
    if plan.get("axis") not in ("horizontal","vertical"):
        problems.append("Confirm the horizontal or vertical axis.")
    rows=plan.get("nodes")
    if not isinstance(rows,list) or not 1<=len(rows)<=8 or any(not isinstance(n,dict) for n in rows):
        return problems+["Provide one to eight ordered nodes."]
    keys=[]
    for i,node in enumerate(rows):
        label=node.get("label")
        if not isinstance(label,str) or not label.strip() or not isinstance(node.get("asset"),str) or not node.get("asset"):
            problems.append(f"Node {i+1} needs an exact label and an SVG, PNG or JPEG asset.")
        key=node.get("id")
        if not isinstance(key,str) or not key.strip() or key in keys:
            problems.append(f"Node {i+1} needs a unique id.")
        keys.append(key)
    edges=plan.get("edges")
    if not isinstance(edges,list):
        return problems+["Specify edges explicitly. Use [] only if no arrows are required."]
    used=set()
    for i,pair in enumerate(edges):
        if not isinstance(pair,list) or len(pair)!=2 or any(k not in keys for k in pair):
            problems.append(f"Check endpoints of arrow {i+1}.");continue
        a,b=map(keys.index,pair)
        if abs(a-b)!=1 or min(a,b) in used:
            problems.append(f"Arrow {i+1} is repeated or not between adjacent nodes. Review separately.")
        used.add(min(a,b))
    if "title" in plan and not isinstance(plan["title"],str):
        problems.append("Provide the exact panel title.")
    return problems

def compose(plan, style, input_dir, output, reserved, engine):
    problems=plan_issues(plan)
    if problems:return None,problems
    filename=plan["file"]; preview=Path(filename).with_suffix(".png").name
    if set((filename.casefold(),preview.casefold())) & {Path(p).name.casefold() for p in reserved}:
        return None,["New panel name collides with an existing or requested figure."]
    nodes=plan["nodes"]; vertical=plan["axis"]=="vertical"
    palette=style.get("palette",{}); typo=style.get("typography",{}); geo=style.get("geometry",{})
    if not all(isinstance(x,dict) for x in (palette,typo,geo)):
        return None,["Check palette, typography and geometry in style_tokens."]
    family=style.get("font_family") or typo.get("font_family")
    line=palette.get("neutral_stroke") or style.get("primary_color")
    bg=palette.get("panel_bg") or style.get("background")
    accent=palette.get("primary") or style.get("primary_color")
    if not family or not all(isinstance(x,str) and re.fullmatch(r"#[\da-fA-F]{6}",x) for x in [line,bg,accent]):
        return None,["Supply the font, foreground and background in the shared style. Use six-digit hex colors."]
    fs=float(typo.get("label_pt",12))*4/3; ts=float(typo.get("title_pt",15))*4/3
    radius=float(geo.get("rect_border_radius_px",6)); sw=float(geo.get("stroke_width_px",style.get("stroke_width",2)))
    if not (9<=fs<=42 and 10<=ts<=52 and 0<=radius<=42 and .4<=sw<=8):
        return None,["Check readable type sizes, border radius and line width."]
    def span(s,size):
        return math.ceil(size*sum(1.1 if ord(c)>255 or c in "MW@" else .72 for c in s))
    title=plan.get("title",""); margin=24;gap=66
    width=max(174,max(span(n["label"],fs) for n in nodes)+40);height=math.ceil(112+1.8*fs)
    count=len(nodes);cx=1 if vertical else count;cy=count if vertical else 1
    header=math.ceil(ts*1.8+8) if title else 0
    group=cx*width+(cx-1)*gap;W=max(group,span(title,ts)+12)+2*margin
    H=2*margin+header+cy*height+(cy-1)*gap
    if W>3200 or H>2300 or any('\n' in v or '\r' in v for v in [title]+[n["label"] for n in nodes]):
        return None,["Review long labels or multiline layout without changing the source wording."]
    offset=0
    if "canvas" in plan:
        canvas=plan["canvas"]
        if not isinstance(canvas,list) or len(canvas)!=2 or not all(type(v)==int and v>0 for v in canvas):
            return None,["Supply integer SVG canvas width and height."]
        if canvas[0]<W or canvas[1]<H or canvas[0]>3200 or canvas[1]>2300:
            return None,[f"Cannot fit the requested canvas without changing type or content. Need at least {W} by {H}."]
        offset=(canvas[1]-H)/2
        W,H=canvas
    ns="{http://www.w3.org/2000/svg}";ET.register_namespace("",ns[1:-1])
    doc=ET.Element(ns+"svg",dict(width=str(W),height=str(H),viewBox=f"0 0 {W} {H}"))
    def elem(kind,**attrs):
        return ET.SubElement(doc,ns+kind,{k.replace("_","-"):str(v) for k,v in attrs.items()})
    elem("rect",x=0,y=0,width=W,height=H,fill=bg)
    if title:elem("text",x=margin,y=margin+offset+ts,font_size=ts,font_weight=600,font_family=family,fill=accent).text=title
    tracks=[];centers={};tokens=[];bboxes=[]
    for i,n in enumerate(nodes):
        x=(W-group)/2+(0 if vertical else i*(width+gap));y=margin+offset+header+(i*(height+gap) if vertical else 0)
        center=(x+width/2,y+height/2);centers[n["id"]]=center
        elem("rect",x=x,y=y,width=width,height=height,rx=radius,ry=radius,fill=bg,stroke=accent,stroke_width=sw)
        slot="node"+str(i+1)
        elem("rect",id=slot,x=center[0]-42,y=y+12,width=84,height=84)
        tokens.append(dict(target_id=slot,asset=n["asset"],stage=n["id"]))
        bboxes.append([center[0]-42,y+12,center[0]+42,y+96])
        elem("text",x=center[0],y=y+height-17,text_anchor="middle",font_family=family,font_size=fs,fill=line).text=n["label"]
    for i,(src,dst) in enumerate(plan["edges"]):
        a,b=centers[src],centers[dst];axis=1 if vertical else 0
        direction=1 if b[axis]>a[axis] else -1
        def xy(offset,side=0):
            pos=list(a);pos[axis]+=direction*((height if vertical else width)/2+offset);pos[1-axis]+=side
            return pos
        start,tip=xy(7),xy(gap-7)
        elem("line",x1=start[0],y1=start[1],x2=xy(gap-17)[0],y2=xy(gap-17)[1],stroke=line,stroke_width=max(sw,2))
        elem("polygon",points=" ".join(f"{x},{y}" for x,y in [tip,xy(gap-20,-7),xy(gap-20,7)]),fill=line)
        tracks.append(dict(source=src,target=dst,start=start,tip=tip,direction=(("up","down") if vertical else ("left","right"))[direction>0]))
    svg,facts=engine.bind(ET.tostring(doc,encoding="unicode"),tokens,input_dir)
    root=engine.safe_svg(svg)
    words=[e.text for e in root.findall(ns+"text")]
    if words!=([title] if title else [])+[n["label"] for n in nodes] or len(facts)!=len(nodes):
        return None,["Node labels or object count changed during binding."]
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return None,["Install Pillow for the mandatory preview readback before adding this panel."]
    with tempfile.TemporaryDirectory(dir=output) as folder:
        stage=Path(folder);p=stage/preview
        (stage/filename).write_bytes((svg+"\n").encode("utf8"))
        backend=engine.render(svg,p)
        with Image.open(p) as im:
            im.load();rgb=im.convert("RGB");ratio=im.width/W
            if abs(ratio-im.height/H)>.01:return None,["Preview scale is inconsistent."]
            ink=[]
            for box in bboxes:
                tile=rgb.crop(tuple(round(v*ratio) for v in box))
                diff=ImageChops.difference(tile,Image.new("RGB",tile.size,bg))
                ink.append(sum(diff.convert("L").histogram()[13:]))
            if any(q<12 for q in ink):return None,["A supplied asset has no measurable foreground in the rendered output."]
        for f in [filename,preview]:
            if (output/f).exists() and (output/f).read_bytes()!=(stage/f).read_bytes():
                return None,["An existing file differs. Use a fresh output directory for this revision."]
        for f in [filename,preview]:
            if not (output/f).exists():(stage/f).replace(output/f)
    return dict(file=filename,preview=preview,backend=backend,labels=words,assets=facts,edges=tracks,
                icon_pixels=ink,viewBox=root.get("viewBox"),axis=plan["axis"]),[]
