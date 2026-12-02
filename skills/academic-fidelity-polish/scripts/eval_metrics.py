#!/usr/bin/env python3
"""Reusable evaluation scorecard calculator and offline deterministic trap verifier.

Pure Python 3.9+ stdlib.
  1. --scorecard <file> [--baseline <file>]: computes exact self-evaluation metrics
     (and optional paired A/B deltas) from real filled scorecards (assets/scorecard-template.json).
  2. --verify-traps: runs 12 synthetic adversarial fidelity traps completely offline to
     verify deterministic guardrail behavior (explicitly labeled synthetic regression probes,
     NOT official challenge cases or baseline-agent leaderboard scores).
"""

from __future__ import annotations

import argparse
import json
import sys
sys.dont_write_bytecode = True
import tempfile
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import fidelity_audit as fa


RUBRIC_KEYS = (
    "hard_error_fix",
    "semantic_fact_fidelity",
    "terminology_consistency",
    "register_fit",
    "minimal_edit",
    "reason_verifiability",
    "completeness",
)


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den * 100.0, 2)


def compute_scorecard_metrics(card: dict[str, Any]) -> dict[str, Any]:
    units = card.get("unit_scores", [])
    if not isinstance(units, list):
        raise ValueError("scorecard unit_scores must be a list")
    ts = card.get("task_summary", {})

    n = len(units)
    dim_means: dict[str, float | None] = {}
    for key in RUBRIC_KEYS:
        vals = [u[key] for u in units if isinstance(u.get(key), (int, float))]
        dim_means[key] = round(sum(vals) / len(vals), 3) if vals else None

    semantic_preserved = sum(1 for u in units if u.get("semantic_fact_fidelity") == 2)
    traceable_units = sum(1 for u in units if u.get("reason_verifiability") == 2)

    return {
        "condition": card.get("run_metadata", {}).get("condition", "unknown"),
        "unit_count": n,
        "hard_error_fix_rate_pct": _ratio(
            int(ts.get("confirmed_hard_errors_fixed", 0)),
            int(ts.get("confirmed_hard_errors_total", 0)),
        ),
        "semantic_preservation_rate_pct": _ratio(semantic_preserved, n),
        "terminology_compliance_rate_pct": _ratio(
            int(ts.get("term_items_compliant", 0)),
            int(ts.get("term_items_total", 0)),
        ),
        "task_coverage_rate_pct": _ratio(
            int(ts.get("required_deliverables_completed", 0)),
            int(ts.get("required_deliverables_total", 0)),
        ),
        "traceable_log_rate_pct": _ratio(traceable_units, n),
        "dimension_means_0_to_2": dim_means,
        "rework_burden": {
            "rework_items_count": ts.get("rework_items_count"),
            "interaction_rounds": ts.get("interaction_rounds"),
            "human_verification_minutes": ts.get("human_verification_minutes"),
        },
    }


def compare_scorecards(base_metrics: dict[str, Any], cand_metrics: dict[str, Any]) -> dict[str, Any]:
    deltas: dict[str, float | None] = {}
    for key in (
        "hard_error_fix_rate_pct",
        "semantic_preservation_rate_pct",
        "terminology_compliance_rate_pct",
        "task_coverage_rate_pct",
        "traceable_log_rate_pct",
    ):
        b, c = base_metrics.get(key), cand_metrics.get(key)
        deltas[key] = round(c - b, 2) if (b is not None and c is not None) else None
    return {
        "baseline": base_metrics,
        "candidate": cand_metrics,
        "delta_candidate_minus_baseline": deltas,
    }


def run_synthetic_traps() -> dict[str, Any]:
    """Execute 12 deterministic synthetic traps verifying fidelity_audit.py catches silent drifts."""
    traps = [
        {
            "name": "inequality_direction_flip",
            "src": ["Accept when (latency ≤ 8 ms)."],
            "dst": ["Accept when (latency > 8 ms)."],
            "expect_exit": 1,
            "expect_check": "numeric_bounds",
        },
        {
            "name": "inequality_operator_deleted",
            "src": ["Significance was defined at p < 0.05."],
            "dst": ["Significance was defined at p = 0.05."],
            "expect_exit": 1,
            "expect_check": "numeric_bounds",
        },
        {
            "name": "compound_unit_swap",
            "src": ["Mice received 10 mg/kg daily."],
            "dst": ["Mice received 10 mg/L daily."],
            "expect_exit": 1,
            "expect_check": "measurements",
        },
        {
            "name": "chemical_subscript_corruption",
            "src": ["Ambient PM2.5 and CO2 concentrations rose."],
            "dst": ["Ambient PM10 and CO2 concentrations rose."],
            "expect_exit": 1,
            "expect_check": "sci_tokens",
        },
        {
            "name": "author_year_citation_corruption",
            "src": ["Prior findings (Smith et al., 2020) support this mechanism."],
            "dst": ["Prior findings (Smyth et al., 2020) support this mechanism."],
            "expect_exit": 1,
            "expect_check": "citations",
        },
        {
            "name": "figure_panel_swap",
            "src": ["Expression increased in Supplementary Fig. S2a."],
            "dst": ["Expression increased in Supplementary Fig. S2b."],
            "expect_exit": 1,
            "expect_check": "crossrefs",
        },
        {
            "name": "cross_sentence_hedge_swap",
            "src": ["Compound A may inhibit growth.", "Compound B inhibits growth."],
            "dst": ["Compound A inhibits growth.", "Compound B may inhibit growth."],
            "expect_exit": 1,
            "expect_check": "edit_claim_scope",
        },
        {
            "name": "correlation_upgraded_to_causation",
            "src": ["Sleep duration was associated with memory scores."],
            "dst": ["Sleep duration caused memory scores."],
            "expect_exit": 1,
            "expect_check": "claim_relations",
        },
        {
            "name": "negation_shifted_across_sentences",
            "src": ["Cytokine X was not detected.", "Cytokine Y was detected."],
            "dst": ["Cytokine X was detected.", "Cytokine Y was not detected."],
            "expect_exit": 1,
            "expect_check": "edit_claim_scope",
        },
        {
            "name": "currency_not_false_positive_math",
            "src": ["The assay costs $50 per sample and saves $80 overall."],
            "dst": ["This assay costs $50 per sample and saves $80 overall."],
            "expect_exit": 0,
            "expect_check": None,
        },
        {
            "name": "hyphen_range_to_endash_accepted",
            "src": ["Samples were incubated for 10-20 min at -5 °C."],
            "dst": ["Samples were incubated for 10–20 min at -5 °C."],
            "expect_exit": 0,
            "expect_check": None,
        },
        {
            "name": "bilingual_zh_en_crossref_and_unit_pass",
            "src": ["如 图 2a 所示，样本在 2 小时后可能出现下降。"],
            "dst": ["As shown in Fig. 2a, samples may decline after 2 h."],
            "expect_exit": 0,
            "expect_check": None,
            "mode": "translate",
        },
    ]

    results = []
    all_ok = True
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for idx, trap in enumerate(traps, start=1):
            src_p = root / f"t{idx}_src.md"
            dst_p = root / f"t{idx}_dst.md"
            log_p = root / f"t{idx}_log.jsonl"
            rep_p = root / f"t{idx}_rep.json"
            src_p.write_text("\n".join(trap["src"]) + "\n", encoding="utf-8")
            dst_p.write_text("\n".join(trap["dst"]) + "\n", encoding="utf-8")
            recs = [
                {
                    "id": f"S{i}",
                    "source_ref": f"synthetic / S{i}",
                    "source": s,
                    "polished": d,
                    "action": "keep" if s == d else "edit",
                    "categories": ["none"] if s == d else ["grammar"],
                    "reason": "" if s == d else "Synthetic verification probe.",
                    "uncertainty": "",
                }
                for i, (s, d) in enumerate(zip(trap["src"], trap["dst"]), start=1)
            ]
            log_p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
            ns = fa.build_parser().parse_args([
                "--source", str(src_p),
                "--target", str(dst_p),
                "--edits", str(log_p),
                "--report", str(rep_p),
                "--mode", trap.get("mode", "polish"),
                "--require-full-coverage",
                "--strict-warnings",
            ])
            report, code, _ = fa.run(ns)
            fired = {e["check"] for e in report["errors"]} | {w["check"] for w in report["warnings"]}
            ok = (code == trap["expect_exit"]) and (trap["expect_check"] is None or trap["expect_check"] in fired)
            if not ok:
                all_ok = False
            results.append({
                "trap": trap["name"],
                "expected_exit": trap["expect_exit"],
                "actual_exit": code,
                "expected_check": trap["expect_check"],
                "fired_checks": sorted(fired),
                "verified": ok,
            })

    return {
        "synthetic_probe_suite": True,
        "note": "Offline deterministic capability verification on synthetic fixtures (not official challenge cases).",
        "total_traps": len(results),
        "passed_traps": sum(1 for r in results if r["verified"]),
        "all_verified": all_ok,
        "details": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scorecard", type=Path, help="Filled evaluation scorecard JSON")
    parser.add_argument("--baseline", type=Path, help="Optional baseline scorecard JSON for paired comparison")
    parser.add_argument("--verify-traps", action="store_true", help="Run 12 offline synthetic adversarial verification probes")
    args = parser.parse_args()

    if not args.scorecard and not args.verify_traps:
        parser.error("specify --scorecard and/or --verify-traps")

    output: dict[str, Any] = {}
    exit_code = 0

    if args.scorecard:
        cand = compute_scorecard_metrics(json.loads(args.scorecard.read_text(encoding="utf-8-sig")))
        if args.baseline:
            base = compute_scorecard_metrics(json.loads(args.baseline.read_text(encoding="utf-8-sig")))
            output["scorecard_comparison"] = compare_scorecards(base, cand)
        else:
            output["scorecard_metrics"] = cand

    if args.verify_traps:
        traps = run_synthetic_traps()
        output["trap_verification"] = traps
        if not traps["all_verified"]:
            exit_code = 1

    print(json.dumps(output, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
