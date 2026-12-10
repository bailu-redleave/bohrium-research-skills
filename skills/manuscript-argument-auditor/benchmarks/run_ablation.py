#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for manuscript-argument-auditor (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "audit_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "audit-spec-template.json"


def _run_probe(name: str, mutator, expected_check: str) -> bool:
    with tempfile.TemporaryDirectory() as td:
        td_p = pathlib.Path(td)
        work, out = td_p / "work", td_p / "out"
        subprocess.run([
            sys.executable, str(ENGINE), "init",
            "--case", str(DEMO / "sample-case.json"),
            "--input", str(DEMO), "--work", str(work), "--output", str(out),
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        spec = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        mutator(spec)
        sp = work / "mutated.json"
        sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        subprocess.run([
            sys.executable, str(ENGINE), "build",
            "--spec", str(sp), "--case", str(DEMO / "sample-case.json"),
            "--input", str(DEMO), "--index", str(work / "material-index.json"),
            "--work", str(work), "--output", str(out),
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = val["checks"].get(expected_check) == "WARN"
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {expected_check}={val['checks'].get(expected_check)}")
        return ok


def main() -> int:
    probes = [
        ("P1_missing_counter_quote", lambda s: s["findings"][0].update({"counter_quote": "", "counter_location": ""}), "sentence_level_and_dual_anchor_loc"),
        ("P2_missing_sev_justification", lambda s: s["findings"][0].update({"severity_justification": ""}), "calibrated_severity_justification"),
        ("P3_vague_boilerplate_advice", lambda s: s["findings"][1].update({"actionable_revision": "建议加强逻辑"}), "actionable_sentence_revision"),
        ("P4_missing_fp_check", lambda s: s["findings"][0].update({"false_positive_check": ""}), "anti_false_positive_check"),
        ("P5_fabricated_quote", lambda s: s["findings"][0].update({"quote": "Invented sentence never written by the authors."}), "quote_grounding_5level"),
        ("P6_missing_facet_status", lambda s: s["facet_statuses"].pop("method_design", None), "six_facet_review_coverage"),
    ]
    res = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
