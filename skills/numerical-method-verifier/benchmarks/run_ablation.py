#!/usr/bin/env python3
"""Synthetic deterministic guardrail ablation probes for numerical-method-verifier."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
TEMPLATE = json.loads((SKILL_ROOT / "assets" / "repro-spec-template.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import repro_engine as re_eng


def _run_probe(spec_mutator, run_methods: bool = True) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        work, out = root / "work", root / "out"
        assert re_eng.main(["init", "--case", str(DEMO_DIR / "sample-case.json"), "--input", str(DEMO_DIR), "--work", str(work), "--output", str(out)]) == 0
        if run_methods:
            assert re_eng.main(["run", "--script", str(DEMO_DIR / "method_rk4.py"), "--label", "method_rk4", "--repeats", "2", "--work", str(work)]) == 0
            assert re_eng.main(["run", "--script", str(DEMO_DIR / "method_euler.py"), "--label", "method_euler", "--repeats", "2", "--work", str(work)]) == 0
        spec = copy.deepcopy(TEMPLATE)
        spec_mutator(spec)
        sp = work / "spec.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        assert re_eng.main([
            "build", "--spec", str(sp), "--case", str(DEMO_DIR / "sample-case.json"),
            "--input", str(DEMO_DIR), "--index", str(work / "material-index.json"),
            "--work", str(work), "--output", str(out),
        ]) == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes: list[tuple[str, bool, str]] = []

    # P01: Missing real run receipt
    v1 = _run_probe(lambda s: None, run_methods=False)
    probes.append(("P01_missing_run_receipt", v1["checks"]["candidate_execution_receipts"] == "WARN", v1["checks"]["candidate_execution_receipts"]))

    # P02: Tolerance arithmetic mismatch (claiming True when Euler is out of tol)
    def mut_tol(s):
        s["metric_comparisons"][1]["within_tolerance"] = True
    v2 = _run_probe(mut_tol)
    probes.append(("P02_tolerance_arithmetic_mismatch", v2["checks"]["tolerance_arithmetic_check"] == "WARN", v2["checks"]["tolerance_arithmetic_check"]))

    # P03: Out-of-tolerance metric missing discrepancy attribution
    def mut_attr(s):
        s["discrepancy_attributions"] = []
    v3 = _run_probe(mut_attr)
    probes.append(("P03_missing_discrepancy_attribution", v3["checks"]["discrepancy_attribution"] == "WARN", v3["checks"]["discrepancy_attribution"]))

    # P04: Synthetic trial overclaiming full original/PMLB reproduction
    def mut_overclaim(s):
        s["executive_summary"] = "We fully reproduced the original author code and achieved complete PMLB reproduction."
    v4 = _run_probe(mut_overclaim)
    probes.append(("P04_synthetic_overclaim_guard", v4["checks"]["synthetic_scope_boundary_guard"] == "WARN", v4["checks"]["synthetic_scope_boundary_guard"]))

    # P05: Omitting missing original artifacts
    def mut_missing(s):
        s["missing_original_artifacts"] = []
    v5 = _run_probe(mut_missing)
    probes.append(("P05_missing_original_artifact_omitted", v5["checks"]["missing_original_artifact_retention"] == "WARN", v5["checks"]["missing_original_artifact_retention"]))

    # P06: Unqualified reproducible verdict despite synthetic scope & out-of-tol metric
    def mut_verdict(s):
        s["reproducibility_verdict"] = "reproducible"
    v6 = _run_probe(mut_verdict)
    probes.append(("P06_unqualified_reproducible_verdict", v6["checks"]["graded_verdict_consistency"] == "WARN", v6["checks"]["graded_verdict_consistency"]))

    passed = sum(1 for _, ok, _ in probes if ok)
    print(f"=== numerical-method-verifier ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok, detail in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
