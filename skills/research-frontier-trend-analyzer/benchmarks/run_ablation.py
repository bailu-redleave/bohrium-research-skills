#!/usr/bin/env python3
"""Synthetic adversarial guardrail probes for research-frontier-trend-analyzer."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE = json.loads((SKILL_ROOT / "assets" / "frontier-spec-template.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import frontier_engine as fe


def _run_probe(mutator) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        work, out = root / "work", root / "out"
        assert fe.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]) == 0
        spec = copy.deepcopy(TEMPLATE)
        mutator(spec)
        sp = work / "spec.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        assert fe.main(["build", "--spec", str(sp), "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out)]) == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes = []
    # P01: Wrong temporal slice share
    v1 = _run_probe(lambda s: s["temporal_trends"]["time_slices"][0].update({"share": 0.99}))
    probes.append(("P01_temporal_share_mismatch", v1["checks"]["temporal_arithmetic_and_date_basis"] == "WARN"))

    # P02: Citations-only representative selection
    def mut_cit(s):
        for r in s["representative_works"]:
            r["selection_criterion"] = "highest_citations"
    v2 = _run_probe(mut_cit)
    probes.append(("P02_citations_only_reps", v2["checks"]["representative_works_coverage"] == "WARN"))

    # P03: Research gap missing exclusion evidence
    v3 = _run_probe(lambda s: s["research_gaps"][0].update({"exclusion_or_scope_evidence": ""}))
    probes.append(("P03_gap_missing_exclusion", v3["checks"]["grounded_research_gaps"] == "WARN"))

    # P04: Overclaiming global novelty / completed experiments
    v4 = _run_probe(lambda s: s.update({"executive_summary": "This proves global novelty across exhaustive world literature and completed wet-lab experiments."}))
    probes.append(("P04_global_overclaim_blocked", v4["checks"]["bounded_scope_no_overclaim"] == "WARN"))

    # P05: Ungrounded quote
    v5 = _run_probe(lambda s: s["research_gaps"][0].update({"quote": "Fabricated sentence never in corpus."}))
    probes.append(("P05_ungrounded_quote_caught", v5["checks"]["quote_grounding_5level"] == "WARN"))

    passed = sum(1 for _, ok in probes if ok)
    print(f"=== research-frontier-trend-analyzer ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
