"""Build a fresh synthetic example in a separate folder."""
import sys
sys.dont_write_bytecode=True
import argparse, json, subprocess, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def write(file, content):
    if not isinstance(content,str):
        content=json.dumps(content,ensure_ascii=False,indent=2)
    file.write_bytes(content.encode("utf8"))
    return file

def run(*args):
    subprocess.run([sys.executable,"-B",*map(str,args)],check=True)

def main():
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("parent",type=Path,help="Parent directory for a new example folder")
    base=args.parse_args().parent.resolve()
    base.mkdir(parents=True,exist_ok=True)
    d=Path(tempfile.mkdtemp(dir=base,prefix="local-demo-"))
    i,w,o=[d/q for q in ("input","work","output")]
    for path in (i,w,o):
        path.mkdir()
    common=["--case",i/"case.json","--input",i,"--work",w,"--output",o]
    try:
        from PIL import Image,ImageDraw,ImageFont
    except ImportError as exc:
        raise RuntimeError("Install Pillow to run this component. Missing module: " + str(exc.name)) from exc
    engine=ROOT/"scripts/label_fix_guard.py"
    choices=["DejaVuSans.ttf","arial.ttf","LiberationSans-Regular.ttf","/System/Library/Fonts/Supplemental/Arial.ttf"]
    try:
        from matplotlib.font_manager import findfont
        choices.append(findfont("DejaVu Sans"))
    except ImportError:
        pass
    for name in choices:
        try:
            font=ImageFont.truetype(name,21)
            break
        except OSError:
            continue
    else:
        raise SystemExit("Specify an installed TrueType font in choices.")
    src=i/"axis.png"
    im=Image.new("RGB",(620,288),"white")
    pen=ImageDraw.Draw(im)
    pen.line([(60,24),(60,214),(573,214)],fill="#1B3955",width=3)
    pen.line([(90,165),(217,102),(328,137),(461,73),(540,46)],fill="#136F68",width=5)
    pen.text((240,236),"Presure (kPa)",font=font,fill="#1B3955")
    im.save(src)
    write(i/"case.json",dict(case_id="LOCAL_LABEL",image=src.name,output_contract=dict(required_files=["fixed_figure.png","seam_audit.json","result.json"])))
    write(i/"terms.json",dict(terms=[dict(source="Presure (kPa)",target="Pressure (kPa)")]))
    run(engine,"init",*common)
    label=dict(label_id="x",original_text="Presure (kPa)",expected_text="Pressure (kPa)",box=[168,221,467,282],background="white",verified_in_figure=False)
    cfg=dict(requested_language_mode="en",edit_mode="typeset",labels=[label],protected_boxes=[[0,0,620,218]],font_file=str(font.path),
             typeset_report="layout.json",min_px=14,max_px=22,padding=6,font_rules_followed=False,non_target_graphics_preserved=False)
    spec=write(w/"labels-spec.json",cfg)
    run(engine.with_name("typeset.py"),src,spec,o/"figure.png",w/"layout.json")
    run(engine,"build",*common,"--spec",spec)
    print("Open output/figure.png and work/audit_sheet.png. Check the label, font and non-label content before recording approval.")
    print("Rebuild with --strict, then run the output verifier. Visual approval is pending.")

    print("Example:",d)

if __name__=="__main__":
    main()
