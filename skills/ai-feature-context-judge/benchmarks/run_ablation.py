#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "docx_candidate_judge.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

def _base_spec():
    return {
        "case_id": "DEMO_CJ01",
        "expected_candidate_ids": ["C01-1", "C01-8"],
        "judgments": [
            {
                "candidate_id": "C01-1",
                "observed_feature": "空泛夸大式强调语（里程碑式突破）",
                "verdict": "应修改",
                "contextual_function": "缺乏数据支撑的修辞放大，不承担科学定义或边界功能",
                "traceable_evidence": "更是领域内里程碑式突破",
                "handling_direction": "删去夸张修饰，改以具体实测指标表述（本题不改写原文）",
                "is_grouped_candidate": False,
            },
            {
                "candidate_id": "C01-8",
                "observed_feature": "同段内序数枚举（其一、其二）",
                "verdict": "应保留",
                "contextual_function": "清晰交代实验记录顺序，属于正常方法步骤枚举",
                "traceable_evidence": "其一，记录基线温度；其二，记录反应时长。",
                "handling_direction": "保留原结构，不因表层序数形式强行删改",
                "is_grouped_candidate": True,
            },
        ],
        "uncertainties": [],
        "contract_fields": {},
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
        s1 = _base_spec(); s1["judgments"][0]["verdict"] = "视情况修改"
        probes.append(("P1_non_binary_verdict", _run(inp, work, out / "p1", s1) != 0))
        s2 = _base_spec(); s2["judgments"] = [s2["judgments"][0]]
        probes.append(("P2_missing_candidate", _run(inp, work, out / "p2", s2) != 0))
        s3 = _base_spec(); s3["judgments"].append({**s3["judgments"][0], "candidate_id": "C01-99"})
        probes.append(("P3_out_of_scope_candidate", _run(inp, work, out / "p3", s3) != 0))
        s4 = _base_spec(); s4["judgments"][0]["rewritten_text"] = "擅自改写后的文本"
        probes.append(("P4_forbidden_rewrite", _run(inp, work, out / "p4", s4) != 0))
        s5 = _base_spec(); s5["judgments"].append(dict(s5["judgments"][1]))
        probes.append(("P5_duplicate_grouped_candidate", _run(inp, work, out / "p5", s5) != 0))
        s6 = _base_spec(); s6["judgments"][0]["contextual_function"] = ""
        probes.append(("P6_missing_context_function", _run(inp, work, out / "p6", s6) != 0))
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
