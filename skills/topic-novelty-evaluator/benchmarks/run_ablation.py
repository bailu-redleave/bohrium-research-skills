#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for topic-novelty-evaluator (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "eval_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "eval-spec-template.json"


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
        ("P1_missing_falsification", lambda s: s["rq_decomposition"].update({"falsification_condition": ""}), "falsifiable_rq_5slots"),
        ("P2_dropped_source", lambda s: s["source_screening"].pop(), "source_screening_100pct"),
        ("P3_contradictory_novelty", lambda s: s["novelty_claims"][0].update({"novelty_type": "already_covered", "coverage_verdict": "novel_within_corpus"}), "novelty_boundary_taxonomy"),
        ("P4_unconditional_feasible", lambda s: s["feasibility_assessment"].update({"overall_verdict": "conditionally_feasible", "conditions_for_success": []}), "conditional_feasibility_audit"),
        ("P5_omitted_counter_evidence", lambda s: s["conflicting_evidence"].clear(), "counter_evidence_and_gaps"),
        ("P6_global_novelty_overclaim", lambda s: s.update({"executive_summary": "Global novelty proven and completed physical experiments confirmed our 100% feasible design."}), "bounded_scope_no_overclaim"),
    ]
    res = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
