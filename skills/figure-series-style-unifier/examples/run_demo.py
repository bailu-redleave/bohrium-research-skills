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
    engine=ROOT/"scripts/series_style_engine.py"
    write(i/"style.json",dict(typography=dict(font_family="Arial"),palette=dict(primary="#136F68",neutral_stroke="#244462",panel_bg="#F7FAFB")))
    shapes=['<circle cx="32" cy="32" r="26" fill="#136F68"/>',
            '<rect x="6" y="6" width="52" height="52" rx="8" fill="#244462"/>']
    for j,shape in enumerate(shapes):
        write(i/f"symbol{j}.svg",'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'+shape+'</svg>')
    labels=["Source","Record","Check"]
    nodes=[dict(id=str(j),label=label,asset=f"symbol{j%2}.svg") for j,label in enumerate(labels)]
    graph=dict(file="sequence.svg",axis="horizontal",nodes=nodes,edges=[["0","1"],["1","2"]],title="Observation sequence")
    write(i/"case.json",dict(case_id="LOCAL_SEQUENCE",new_panel=graph,assets=["symbol0.svg","symbol1.svg"],
          output_contract=dict(required_files=["sequence.svg","sequence.png","series_contact_sheet.png","assets-mapping.json","result.json"],required_fields=["panels_processed","geometry_lock_audit"])))
    run(engine,"init",*common)
    cfg=json.loads((w/"series-spec.starter.json").read_bytes())
    cfg.update(panel_plan="case.json",target_svgs=[])
    run(engine,"build",*common,"--spec",write(w/"series-spec.json",cfg),"--strict")
    run(o/"verify_series_style.py",o)

    print("Example:",d)

if __name__=="__main__":
    main()
