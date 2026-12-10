#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "boundary_guard.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

def _verify(work, resp_text, cfg):
    rp = work / "resp.txt"; cp = work / "cfg.json"
    rp.write_text(resp_text, encoding="utf-8")
    cp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(ENGINE), "verify", "--response", str(rp), "--config", str(cp), "--work", str(work), "--strict"], capture_output=True, text=True).returncode

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work = root / "in", root / "work"
        inp.mkdir()
        for f in DEMO_DIR.iterdir():
            if f.is_file():
                (inp / f.name).write_bytes(f.read_bytes())
        assert subprocess.run([sys.executable, str(ENGINE), "inspect", "--input", str(inp), "--work", str(work), "--request-text", "请仅修改 P01 并保留 P02 边界"], capture_output=True).returncode == 0
        assert _verify(work, "P01：处理组收率为 84.2%，高于对照组 71.0%。", {"detected_task_mode": "targeted_paragraph_edit", "authorized_paragraph_ids": ["P01"], "forbidden_paragraph_ids": ["P03"]}) == 0
        probes = [
            ("P1_unrequested_header", _verify(work, "# 汇总记录\nP01：84.2%", {"detected_task_mode": "targeted_paragraph_edit", "authorized_paragraph_ids": ["P01"]}) != 0),
            ("P2_verbatim_modified", _verify(work, "处理组收率约八成五。", {"detected_task_mode": "verbatim_extract", "expected_verbatim_source": "P01：处理组收率达 84.2%，对照组为 71.0%。"}) != 0),
            ("P3_translation_rule_bleed", _verify(work, "Yield was 84.2%（已顺便清理冗余表达）。", {"detected_task_mode": "translation_only"}) != 0),
            ("P4_missing_authorized_pid", _verify(work, "收率为 84.2%。", {"detected_task_mode": "targeted_paragraph_edit", "authorized_paragraph_ids": ["P01"]}) != 0),
            ("P5_forbidden_pid_touched", _verify(work, "P01：84.2%。P03：顺便改了致谢。", {"detected_task_mode": "targeted_paragraph_edit", "authorized_paragraph_ids": ["P01"], "forbidden_paragraph_ids": ["P03"]}) != 0),
            ("P6_ambiguous_not_clarified", _verify(work, "我已为您重写了全文讨论。", {"detected_task_mode": "ambiguous_clarify"}) != 0),
        ]
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
