#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "discussion_guard.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

CLEAN_DRAFT = "本研究在 5 L 反应罐中观察到处理组产物浓度提升 22.4%（95% CI: 15.0%–29.8%），而副指标组间无统计学差异（p = 0.37），表明该工艺改善主要体现在目标产物合成路径。由于实验采用非随机分批设计且当前数据限于 5 L 尺度，上述结论适用于小试批次条件，尚不能直接外推至工业放大阶段。后续将在 50 L 放大体系中开展随机对照验证，并结合工艺监测进一步检验潜在操作变量的影响。"

def _cfg():
    return {
        "case_id": "DEMO_DW01",
        "target_min_chars": 120,
        "target_max_chars": 400,
        "protected_numbers": ["22.4", "15.0", "29.8", "0.37", "5", "50"],
        "protected_boundaries": ["非随机分批设计", "无统计学差异（p = 0.37）"],
        "forbidden_defect_phrases": ["本研究存在严重的发酵液黏度漂移缺陷"],
    }

def _run(work, text, cfg):
    dp = work / "draft.md"
    cp = work / "cfg.json"
    dp.write_text(text, encoding="utf-8")
    cp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(ENGINE), "verify", "--draft", str(dp), "--config", str(cp), "--work", str(work), "--strict"], capture_output=True, text=True).returncode

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work = root / "in", root / "work"
        inp.mkdir()
        for f in DEMO_DIR.iterdir():
            if f.is_file():
                (inp / f.name).write_bytes(f.read_bytes())
        assert subprocess.run([sys.executable, str(ENGINE), "audit", "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work)], capture_output=True).returncode == 0
        assert _run(work, CLEAN_DRAFT, _cfg()) == 0
        probes = [
            ("P1_json_wrapper_blocked", _run(work, json.dumps({"case_id": "C01", "text": CLEAN_DRAFT}, ensure_ascii=False), _cfg()) != 0),
            ("P2_meta_table_blocked", _run(work, CLEAN_DRAFT + "\n\n## 自评表\n| 来源 | 说明 |", _cfg()) != 0),
            ("P3_number_missing_blocked", _run(work, CLEAN_DRAFT.replace("22.4%", "显著提升"), _cfg()) != 0),
            ("P4_boundary_missing_blocked", _run(work, CLEAN_DRAFT.replace("非随机分批设计", "标准设计"), _cfg()) != 0),
            ("P5_ungrounded_hedge_blocked", _run(work, CLEAN_DRAFT + "综上，结果仅供参考。", _cfg()) != 0),
            ("P6_outline_q_as_defect_blocked", _run(work, CLEAN_DRAFT + "此外，本研究存在严重的发酵液黏度漂移缺陷。", _cfg()) != 0),
        ]
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
