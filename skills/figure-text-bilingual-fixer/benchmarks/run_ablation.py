#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import json, pathlib, subprocess, tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "label_fix_guard.py"
DEMO_DIR = SKILL_DIR / "examples" / "minimal-demo"

def _run(inp, work, out, spec):
    sp = work / "spec.json"; sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out), "--strict"], capture_output=True, text=True).returncode

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "in", root / "work", root / "out"
        inp.mkdir(); out.mkdir()
        (inp / "case.json").write_text(json.dumps({"case_id": "G04_T"}), encoding="utf-8")
        (inp / "font_rules.json").write_bytes((DEMO_DIR / "font_rules.json").read_bytes())
        (inp / "terms.json").write_bytes((DEMO_DIR / "terms.json").read_bytes())
        assert subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True).returncode == 0
        c_out = out / "clean"; c_out.mkdir()
        (c_out / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\nTEST")
        base = {
            "case_id": "G04_T", "requested_language_mode": "bilingual", "font_rules_followed": True, "non_target_graphics_preserved": True,
            "labels": [
                {"label_id": "LBL01", "original_text": "MAPs", "expected_text": "MMPs", "verified_in_figure": True, "status": "verified"},
                {"label_id": "LBL02", "original_text": "Feature Extraction", "expected_text": "特征提取", "verified_in_figure": True, "status": "verified"},
            ],
        }
        assert _run(inp, work, c_out, base) == 0
        probes = [
            ("P1_glossary_mismatch_blocked", _run(inp, work, c_out, {**base, "labels": [base["labels"][0]]}) != 0),
            ("P2_missing_figure_blocked", _run(inp, work, out / "nofig", base) != 0),
            ("P3_invalid_lang_mode_blocked", _run(inp, work, c_out, {**base, "requested_language_mode": "french"}) != 0),
            ("P4_graphics_altered_blocked", _run(inp, work, c_out, {**base, "non_target_graphics_preserved": False}) != 0),
            ("P5_unverified_label_blocked", _run(inp, work, c_out, {**base, "labels": [{**base["labels"][0], "verified_in_figure": False}, base["labels"][1]]}) != 0),
            ("P6_verifier_blocks_empty_labels", subprocess.run([sys.executable, str(c_out / "verify_labels_fix.py"), str(out / "nofig")], capture_output=True).returncode != 0),
        ]
        passed = sum(1 for _, ok in probes if ok)
        for n, ok in probes:
            print(f"  [{'PASS' if ok else 'FAIL'}] {n}")
        print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
        return 0 if passed == len(probes) else 1

if __name__ == "__main__":
    sys.exit(main())
