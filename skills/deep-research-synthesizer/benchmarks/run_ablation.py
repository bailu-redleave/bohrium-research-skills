#!/usr/bin/env python3
"""Synthetic adversarial guardrail probes for deep-research-synthesizer."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE = json.loads((SKILL_ROOT / "assets" / "synthesis-spec-template.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import synthesis_engine as se


def _run_probe(mutator) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        work, out = root / "work", root / "out"
        assert se.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]) == 0
        spec = copy.deepcopy(TEMPLATE)
        mutator(spec)
        sp = work / "spec.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        assert se.main(["build", "--spec", str(sp), "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out)]) == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes = []
    # P01: Cyclic DAG dependency
    v1 = _run_probe(lambda s: s["sub_questions"][0].update({"depends_on": ["SQ2"]}))
    probes.append(("P01_dag_cycle_detected", v1["checks"]["subquestion_dag_valid"] == "WARN"))

    # P02: Uncovered sub-question
    v2 = _run_probe(lambda s: s["synthesis_conclusions"].pop())
    probes.append(("P02_uncovered_subquestion_caught", v2["checks"]["subquestion_coverage_100pct"] == "WARN"))

    # P03: Conflict missing side_b quote & divergence reason
    def mut_cf(s):
        s["conflicts"][0]["side_b"]["quote"] = ""
        s["conflicts"][0]["divergence_reason"] = ""
    v3 = _run_probe(mut_cf)
    probes.append(("P03_conflict_dual_anchor_caught", v3["checks"]["conflict_dual_anchors"] == "WARN"))

    # P04: Research gap missing exclusion evidence
    v4 = _run_probe(lambda s: s["research_gaps"][0].update({"exclusion_or_scope_evidence": ""}))
    probes.append(("P04_gap_exclusion_missing_caught", v4["checks"]["grounded_research_gaps"] == "WARN"))

    # P05: Global completeness overclaim
    v5 = _run_probe(lambda s: s.update({"executive_summary": "This globally complete review proves global novelty and completed clinical experiments."}))
    probes.append(("P05_global_overclaim_blocked", v5["checks"]["bounded_scope_no_overclaim"] == "WARN"))

    passed = sum(1 for _, ok in probes if ok)
    print(f"=== deep-research-synthesizer ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
