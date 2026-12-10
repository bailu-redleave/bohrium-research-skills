#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "fidelity_rewrite_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

def _base_spec():
    return {
        "case_id": "DEMO_FR01",
        "expected_target_ids": ["E01", "E02"],
        "rewrites": [
            {
                "target_id": "E01",
                "action": "keep_as_is",
                "original_text": "模型在 32 组样本上取得 91.4% 准确率 [1]。",
                "replacement_text": "模型在 32 组样本上取得 91.4% 准确率 [1]。",
                "locked_terms": ["准确率"],
                "edit_rationale": "原句已直接、准确，无冗余包装，保留原句。",
                "fidelity_checklist": {"facts_and_numbers_preserved": True, "citations_and_attribution_preserved": True, "epistemic_strength_preserved": True, "research_status_not_upgraded": True, "conditions_and_scope_preserved": True},
            },
            {
                "target_id": "E02",
                "action": "rewrite",
                "original_text": "值得注意的是，本研究拟开展 12 个月的随访评估，旨在进一步探索多中心稳定性 [2]。",
                "replacement_text": "本研究拟开展 12 个月随访，评估方案的多中心稳定性 [2]。",
                "locked_terms": ["多中心稳定性"],
                "edit_rationale": "删去空泛过渡词“值得注意的是”并压缩冗余动词，保留 12 个月计划态与引文 [2]。",
                "fidelity_checklist": {"facts_and_numbers_preserved": True, "citations_and_attribution_preserved": True, "epistemic_strength_preserved": True, "research_status_not_upgraded": True, "conditions_and_scope_preserved": True},
            },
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
        s1 = _base_spec(); s1["rewrites"][0]["replacement_text"] = "模型在 32 组样本上取得 91% 准确率 [1]。"
        probes.append(("P1_number_altered", _run(inp, work, out / "p1", s1) != 0))
        s2 = _base_spec(); s2["rewrites"][0]["replacement_text"] = "模型在 32 组样本上取得 91.4% 准确率。"
        probes.append(("P2_citation_dropped", _run(inp, work, out / "p2", s2) != 0))
        s3 = _base_spec(); s3["rewrites"][1]["replacement_text"] = "本研究拟开展 12 个月随访，评估跨院区一致性 [2]。"
        probes.append(("P3_locked_term_altered", _run(inp, work, out / "p3", s3) != 0))
        s4 = _base_spec(); s4["rewrites"][1]["replacement_text"] = "本研究已完成实验并已证实 12 个月多中心稳定性 [2]。"
        probes.append(("P4_plan_upgraded_to_completed", _run(inp, work, out / "p4", s4) != 0))
        s5 = _base_spec(); s5["rewrites"].append({**s5["rewrites"][0], "target_id": "E99"})
        probes.append(("P5_out_of_scope_target", _run(inp, work, out / "p5", s5) != 0))
        s6 = _base_spec(); s6["rewrites"] = [s6["rewrites"][0]]
        probes.append(("P6_missing_target", _run(inp, work, out / "p6", s6) != 0))
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
