#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "hedging_audit_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

def _base_spec():
    return {
        "case_id": "DEMO_HD01",
        "no_edit_needed": False,
        "revised_text": "本组处理后产量提升 18.5%（95% CI: 12.1%–24.9%）。本研究为非随机观察设计，且副产物指标无统计学差异（p = 0.42）。[锁定段：伦理批件编号 IRB-2026-09]。",
        "protected_numbers": ["18.5", "12.1", "24.9", "0.42"],
        "protected_boundaries": ["本研究为非随机观察设计", "副产物指标无统计学差异（p = 0.42）"],
        "locked_spans": ["[锁定段：伦理批件编号 IRB-2026-09]"],
        "major_edits": [
            {
                "edit_id": "ED01",
                "hedge_category": "strawman_then_deny",
                "original_excerpt": "但当然不能断言在所有条件下均成立，且可能还存在其他未测因素，因此结果仅供参考",
                "revised_excerpt": "[REMOVED]",
                "material_basis": "研究记录未报告额外未测混杂因素，该句为先设立全称主张再否认及空泛免责语；已完整保留非随机设计与阴性结果。",
            }
        ],
        "uncertainties": [],
    }

def _run(inp, work, out, spec):
    sp = work / "spec.json"
    sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "sample-case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True).returncode

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "in", root / "work", root / "out"
        inp.mkdir()
        for f in DEMO_DIR.iterdir():
            if f.is_file():
                (inp / f.name).write_bytes(f.read_bytes())
        assert subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "sample-case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True).returncode == 0
        assert _run(inp, work, out / "clean", _base_spec()) == 0
        probes = []
        s1 = _base_spec(); s1["revised_text"] = s1["revised_text"].replace("18.5%", "约两成")
        probes.append(("P1_number_lost", _run(inp, work, out / "p1", s1) != 0))
        s2 = _base_spec(); s2["revised_text"] = s2["revised_text"].replace("本研究为非随机观察设计，", "")
        probes.append(("P2_genuine_boundary_deleted", _run(inp, work, out / "p2", s2) != 0))
        s3 = _base_spec(); s3["revised_text"] = s3["revised_text"].replace("IRB-2026-09", "IRB-2026-10")
        probes.append(("P3_locked_span_modified", _run(inp, work, out / "p3", s3) != 0))
        s4 = _base_spec(); s4["revised_text"] = ""
        probes.append(("P4_empty_revised_text", _run(inp, work, out / "p4", s4) != 0))
        s5 = _base_spec(); s5["major_edits"] = []
        probes.append(("P5_missing_major_edits", _run(inp, work, out / "p5", s5) != 0))
        s6 = _base_spec(); s6["major_edits"][0]["material_basis"] = ""
        probes.append(("P6_missing_material_basis", _run(inp, work, out / "p6", s6) != 0))
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
