#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "relation_layout_guard.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

def _run(inp, work, out, spec):
    sp = work / "spec.json"; sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True).returncode

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "in", root / "work", root / "out"
        inp.mkdir(); out.mkdir()
        (inp / "case.json").write_text(json.dumps({"case_id": "G02_T"}), encoding="utf-8")
        (inp / "relations.json").write_bytes((DEMO_DIR / "relations.json").read_bytes())
        assert subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True).returncode == 0
        c_out = out / "clean"; c_out.mkdir()
        (c_out / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\nTEST")
        base = {"case_id": "G02_T", "target_orientation": "vertical", "verified_nodes": ["A", "B", "C"], "verified_edges": [{"source": "A", "target": "C", "label": "activates"}, {"source": "B", "target": "C", "label": "modulates"}], "layout_changes_summary": "Vertical portrait top-down layout."}
        assert _run(inp, work, c_out, base) == 0
        probes = [
            ("P1_reversed_arrow_blocked", _run(inp, work, c_out, {**base, "verified_edges": [{"source": "C", "target": "A"}, {"source": "B", "target": "C"}]}) != 0),
            ("P2_missing_edge_blocked", _run(inp, work, c_out, {**base, "verified_edges": [{"source": "A", "target": "C"}]}) != 0),
            ("P3_missing_figure_blocked", _run(inp, work, out / "nofig", base) != 0),
            ("P4_empty_edges_blocked", _run(inp, work, c_out, {**base, "verified_edges": []}) != 0),
            ("P5_missing_layout_summary", _run(inp, work, c_out, {**base, "layout_changes_summary": ""}) != 0),
            ("P6_verifier_blocks_missing_changes", subprocess.run([sys.executable, str(c_out / "verify_relation_layout.py"), str(out / "nofig")], capture_output=True).returncode != 0),
        ]
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
