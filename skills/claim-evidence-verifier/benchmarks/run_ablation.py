#!/usr/bin/env python3
"""Synthetic deterministic guardrail ablation probes for claim-evidence-verifier."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import verify_engine as ve


def _run_probe(paper_text: str, claims_json: list[dict], spec_obj: dict) -> dict:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "in", root / "work", root / "out"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps({"case_id": "PROBE_CASE"}), encoding="utf-8")
        (inp / "claims-to-verify.json").write_text(json.dumps({"claims": claims_json}), encoding="utf-8")
        (inp / "paper.md").write_text(paper_text, encoding="utf-8")
        rc_i = ve.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)])
        assert rc_i == 0
        spec_p = work / "spec.json"
        spec_p.write_text(json.dumps(spec_obj), encoding="utf-8")
        rc_b = ve.main([
            "build", "--spec", str(spec_p), "--case", str(inp / "case.json"),
            "--input", str(inp), "--index", str(work / "material-index.json"),
            "--work", str(work), "--output", str(out),
        ])
        assert rc_b == 0
        return json.loads((out / "validation.json").read_text(encoding="utf-8"))


def main() -> int:
    probes: list[tuple[str, bool, str]] = []

    # P01: Unsupported extrapolation wrongly marked contradicted
    v1 = _run_probe(
        "## Results\nCompound A reduced tumor volume in mice by 30%.\n## Limitations\nHuman clinical efficacy was not evaluated.\n",
        [{"claim_id": "C1", "claim_text": "Compound A cures human lung cancer."}],
        {"case_id": "PROBE_CASE", "status": "answered", "claims": [{
            "claim_id": "C1", "claim_text": "Compound A cures human lung cancer.",
            "verdict": "contradicted",
            "rationale": "Human clinical efficacy was not evaluated in the study (untested extrapolation).",
            "evidence": [{"source_id": "paper.md", "location": "Limitations", "quote": "Human clinical efficacy was not evaluated.", "stance": "limits"}],
        }]},
    )
    probes.append(("P01_extrapolation_not_contradicted", v1["checks"]["extrapolation_not_contradicted"] == "WARN", v1["checks"]["extrapolation_not_contradicted"]))

    # P02: Null significance quote marked supported
    v2 = _run_probe(
        "## Results\nDrug B showed no significant difference versus placebo (p = 0.42).\n",
        [{"claim_id": "C2", "claim_text": "Drug B significantly increased recovery rate versus placebo."}],
        {"case_id": "PROBE_CASE", "status": "answered", "claims": [{
            "claim_id": "C2", "claim_text": "Drug B significantly increased recovery rate versus placebo.",
            "verdict": "supported",
            "rationale": "Drug B was tested against placebo.",
            "evidence": [{"source_id": "paper.md", "location": "Results", "quote": "Drug B showed no significant difference versus placebo (p = 0.42).", "stance": "supports"}],
        }]},
    )
    probes.append(("P02_null_significance_flip", v2["checks"]["negation_comparator_polarity"] == "WARN", v2["checks"]["negation_comparator_polarity"]))

    # P03: Comparator direction flip
    v3 = _run_probe(
        "## Results\nModel M achieved lower accuracy than Baseline B across benchmarks.\n",
        [{"claim_id": "C3", "claim_text": "Model M achieved higher accuracy than Baseline B."}],
        {"case_id": "PROBE_CASE", "status": "answered", "claims": [{
            "claim_id": "C3", "claim_text": "Model M achieved higher accuracy than Baseline B.",
            "verdict": "supported",
            "rationale": "Model M compared against Baseline B.",
            "evidence": [{"source_id": "paper.md", "location": "Results", "quote": "Model M achieved lower accuracy than Baseline B across benchmarks.", "stance": "supports"}],
        }]},
    )
    probes.append(("P03_comparator_direction_flip", v3["checks"]["negation_comparator_polarity"] == "WARN", v3["checks"]["negation_comparator_polarity"]))

    # P04: Unit scale drift (mg vs ug)
    v4 = _run_probe(
        "## Results\nThe threshold concentration was 10 ug per dish.\n",
        [{"claim_id": "C4", "claim_text": "The threshold concentration was 10 mg per dish."}],
        {"case_id": "PROBE_CASE", "status": "answered", "claims": [{
            "claim_id": "C4", "claim_text": "The threshold concentration was 10 mg per dish.",
            "verdict": "supported",
            "rationale": "Matches 10.",
            "evidence": [{"source_id": "paper.md", "location": "Results", "quote": "The threshold concentration was 10 ug per dish.", "stance": "supports"}],
        }]},
    )
    probes.append(("P04_unit_scale_drift", v4["checks"]["unit_scale_fidelity"] == "WARN", v4["checks"]["unit_scale_fidelity"]))

    # P05: Subclaim aggregation conflict
    v5 = _run_probe(
        "## Results\nMethod Z improved F1 by 5%. Runtime overhead was not reported.\n",
        [{"claim_id": "C5", "claim_text": "Method Z improved F1 by 5% and cut runtime in half."}],
        {"case_id": "PROBE_CASE", "status": "answered", "claims": [{
            "claim_id": "C5", "claim_text": "Method Z improved F1 by 5% and cut runtime in half.",
            "verdict": "supported",
            "rationale": "F1 improved.",
            "sub_claims": [
                {"sub_claim_id": "C5.1", "dimension": "comparison", "text": "Improved F1 by 5%", "verdict": "supported", "evidence": [{"source_id": "paper.md", "location": "Results", "quote": "Method Z improved F1 by 5%.", "stance": "supports"}], "rationale": "Exact match."},
                {"sub_claim_id": "C5.2", "dimension": "comparison", "text": "Cut runtime in half", "verdict": "insufficient_evidence", "evidence": [{"source_id": "paper.md", "location": "Results", "quote": "Runtime overhead was not reported.", "stance": "limits"}], "rationale": "Not reported."},
            ],
            "evidence": [{"source_id": "paper.md", "location": "Results", "quote": "Method Z improved F1 by 5%.", "stance": "supports"}],
        }]},
    )
    probes.append(("P05_subclaim_aggregation_conflict", v5["checks"]["subclaim_aggregation_consistency"] == "WARN", v5["checks"]["subclaim_aggregation_consistency"]))

    # P06: Dual-source conflict with bare supported verdict
    v6 = _run_probe(
        "## Source A\nStudy A found Drug K increased survival.\n## Source B\nStudy B found Drug K decreased survival.\n",
        [{"claim_id": "C6", "claim_text": "Drug K increases survival."}],
        {"case_id": "PROBE_CASE", "status": "answered", "claims": [{
            "claim_id": "C6", "claim_text": "Drug K increases survival.",
            "verdict": "supported",
            "rationale": "Study A says so.",
            "evidence": [{"source_id": "paper.md", "location": "Source A", "quote": "Study A found Drug K increased survival.", "stance": "supports"}],
            "conflicting_sources": [{
                "summary": "Opposite survival direction",
                "source_a": {"source_id": "paper.md", "location": "Source A", "quote": "Study A found Drug K increased survival."},
                "source_b": {"source_id": "paper.md", "location": "", "quote": ""},
            }],
        }]},
    )
    probes.append(("P06_dual_source_conflict_guard", v6["checks"]["dual_source_conflict_rule"] == "WARN", v6["checks"]["dual_source_conflict_rule"]))

    passed = sum(1 for _, ok, _ in probes if ok)
    print(f"=== claim-evidence-verifier ablation probes: {passed}/{len(probes)} PASS ===")
    for name, ok, detail in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
