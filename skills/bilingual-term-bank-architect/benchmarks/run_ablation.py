#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "term_bank_engine.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

def _base_spec():
    return {
        "case_id": "DEMO_TB01",
        "mode": "audit",
        "library_version": "1.0.0",
        "preserved_existing_ids": ["T01"],
        "sources": [{"source_id": "SRC01", "title": "IUPAC Physisorption Report", "language": "en", "reading_scope": "excerpt_only", "excerpts": [{"excerpt_id": "EX01", "locator": "Sec. 2.1", "quote": "Mesopores are pores of internal width between 2 nm and 50 nm."}]}],
        "terms": [{
            "term_id": "T01", "zh": "介孔", "en": "mesopore", "subfield": "多孔材料吸附表征",
            "definition": "内部孔宽介于 2 nm 与 50 nm 之间的孔道。", "usage_boundary": "仅指孔宽 2–50 nm 区间，不含微孔(<2 nm)或大孔(>50 nm)。",
            "aliases": ["中孔"], "evidence_ids": ["EV01"], "status": "collected", "status_reason": "IUPAC 原文定义直接支撑。"
        }],
        "pending": [{
            "term_id": "T02", "zh": "滞后环", "en": "hysteresis loop", "subfield": "多孔材料吸附表征",
            "definition": "", "usage_boundary": "待补证具体分类定义。", "aliases": [], "evidence_ids": [], "status": "pending", "status_reason": "当前离线摘录缺少该术语原文定义。"
        }],
        "evidence": [{
            "evidence_id": "EV01", "term_id": "T01", "source_id": "SRC01", "excerpt_id": "EX01",
            "quote": "Mesopores are pores of internal width between 2 nm and 50 nm.", "locator": "Sec. 2.1",
            "support_type": "definition", "concept_note": "明确给出介孔 2–50 nm 宽度边界。"
        }],
        "changes": [{"change_id": "CH01", "term_id": "T01", "action": "enrich_definition", "before": "仅词条无定义", "after": "补充 2–50 nm 边界定义并绑定 EV01", "reason": "依据 SRC01 EX01 核实"}],
        "run_meta": {"network_used": False, "model": "test-runner"},
    }

def _run(inp, work, out, spec):
    sp = work / "spec.json"
    sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True).returncode

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "in", root / "work", root / "out"
        inp.mkdir()
        for f in DEMO_DIR.iterdir():
            if f.is_file():
                (inp / f.name).write_bytes(f.read_bytes())
        assert subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "input.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True).returncode == 0
        assert _run(inp, work, out / "clean", _base_spec()) == 0
        probes = []
        s1 = _base_spec(); s1["evidence"][0]["quote"] = "编者转述：介孔大概是几纳米到几十纳米的孔。"
        probes.append(("P1_paraphrase_in_quote_blocked", _run(inp, work, out / "p1", s1) != 0))
        s2 = _base_spec(); s2["terms"][0]["evidence_ids"] = []
        probes.append(("P2_unbacked_collected_term_blocked", _run(inp, work, out / "p2", s2) != 0))
        s3 = _base_spec(); s3["evidence"][0]["support_type"] = "guessed_mapping"
        probes.append(("P3_invalid_support_type_blocked", _run(inp, work, out / "p3", s3) != 0))
        s4 = _base_spec(); s4["pending"][0]["status"] = "collected"
        probes.append(("P4_wrong_pending_status_blocked", _run(inp, work, out / "p4", s4) != 0))
        s5 = _base_spec(); s5["terms"] = []; s5["changes"] = []
        probes.append(("P5_silent_drop_existing_id_blocked", _run(inp, work, out / "p5", s5) != 0))
        s6 = _base_spec(); s6["changes"] = [{"change_id": "CH01", "reason": "revised"}]
        probes.append(("P6_change_missing_before_after_blocked", _run(inp, work, out / "p6", s6) != 0))
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
