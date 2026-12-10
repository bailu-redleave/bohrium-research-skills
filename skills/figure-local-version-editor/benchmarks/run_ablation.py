#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "local_edit_guard.py"

def _make_png(p: pathlib.Path, color):
    try:
        from PIL import Image
        Image.new("RGB", (80, 60), color).save(p)
    except Exception:
        p.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(color) * 10)

def _run(inp, work, out, spec):
    sp = work / "spec.json"; sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True).returncode

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "in", root / "work", root / "out"
        inp.mkdir(); out.mkdir()
        (inp / "case.json").write_text(json.dumps({"case_id": "G03_T"}), encoding="utf-8")
        (inp / "versions.json").write_text(json.dumps({"base_version": "v2"}), encoding="utf-8")
        _make_png(inp / "current.png", (240, 240, 240))
        assert subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True).returncode == 0
        c_out = out / "clean"; c_out.mkdir()
        _make_png(c_out / "figure.png", (200, 100, 100))
        base = {"case_id": "G03_T", "locked_base_image": "current.png", "base_version_label": "v2", "prior_confirmed_edits_preserved": ["round1"], "target_edit_summary": "Recolor box", "protected_regions": ["background"], "edited_figure_filename": "figure.png", "composite_edit_bbox": [10, 10, 30, 30]}
        assert _run(inp, work, c_out, base) == 0
        probes = []
        s1 = {**base, "locked_base_image": "missing.png"}
        probes.append(("P1_missing_base_blocked", _run(inp, work, c_out, s1) != 0))
        p2_out = out / "p2"; p2_out.mkdir()
        probes.append(("P2_missing_figure_blocked", _run(inp, work, p2_out, base) != 0))
        s3 = {**base, "protected_regions": []}
        probes.append(("P3_missing_protected_regions", _run(inp, work, c_out, s3) != 0))
        s4 = {**base, "target_edit_summary": ""}
        probes.append(("P4_missing_edit_summary", _run(inp, work, c_out, s4) != 0))
        probes.append(("P5_changes_md_written", (c_out / "changes.md").is_file() and "v2" in (c_out / "changes.md").read_text(encoding="utf-8")))
        p6_out = out / "p6"; p6_out.mkdir()
        (p6_out / "figure.png").write_bytes(b"x"); (p6_out / "changes.md").write_text("x", encoding="utf-8"); (p6_out / "result.json").write_text("{}", encoding="utf-8")
        r6 = subprocess.run([sys.executable, str(c_out / "verify_local_edit.py"), str(p6_out)], capture_output=True)
        probes.append(("P6_verifier_blocks_missing_comparison", r6.returncode != 0))
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
