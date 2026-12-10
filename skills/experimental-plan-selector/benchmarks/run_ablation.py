#!/usr/bin/env python3
"""Six deterministic ablation probes for experimental-plan-selector (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "selector_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    spec = {
        "case_id": "DEMO_PLAN_SELECTOR_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Prospective aligned comparison only; not claimed as actual executed labs, live vendor quotes, formal safety approvals, or measured future responses.",
        "executive_summary": "Eliminated Route_C (7300 > 5000 USD, 84 > 72 h, 520 > 450 C) and selected Route_B (weighted score 85.0) over Route_A (74.5).",
        "criteria_weights": {
            "objective_fit": 0.25,
            "feasibility_and_resources": 0.25,
            "cost_and_schedule": 0.20,
            "risk_and_fallback": 0.15,
            "evidence_strength": 0.15,
        },
        "hard_constraints": {"budget_cap": 5000.0, "deadline_hours": 72.0},
        "selected_plan_id": "Route_B",
        "selection_rationale": "Route_B meets all hard constraints and achieves highest aligned weighted score (85.0 vs 74.5).",
        "candidate_plans": [
            {
                "plan_id": "Route_A",
                "eligibility_status": "eligible",
                "dimensions": {
                    "objective_fit": {"score": 68, "evidence_source": "candidate_routes.md"},
                    "feasibility_and_resources": {"score": 82, "evidence_source": "lab_pricing_booking.csv"},
                    "cost_and_schedule": {"score": 90, "evidence_source": "candidate_routes.md"},
                    "risk_and_fallback": {"score": 65, "evidence_source": "candidate_routes.md"},
                    "evidence_strength": {"score": 62, "evidence_source": "candidate_routes.md"},
                },
                "cost_breakdown": {"one_time_cost": 400.0, "per_run_cost": 400.0, "runs_count": 4},
                "reported_total_cost": 2000.0,
                "schedule_breakdown_hours": {"prep_hours": 4.0, "booking_wait_hours": 4.0, "execution_hours": 12.0, "assay_hours": 8.0, "rework_buffer_hours": 8.0},
                "reported_total_hours": 36.0,
                "parameter_checks": [{"parameter": "reactor_temp_c", "value": 300.0, "min_allowed": 100.0, "max_allowed": 450.0, "within_bounds": True}],
                "reported_weighted_score": 74.55,
                "rejection_reason": "Cheaper and faster than Route_B but weaker precision, controls, and literature evidence (74.55 vs 85.0).",
            },
            {
                "plan_id": "Route_B",
                "eligibility_status": "eligible",
                "dimensions": {
                    "objective_fit": {"score": 90, "evidence_source": "candidate_routes.md"},
                    "feasibility_and_resources": {"score": 84, "evidence_source": "lab_pricing_booking.csv"},
                    "cost_and_schedule": {"score": 75, "evidence_source": "candidate_routes.md"},
                    "risk_and_fallback": {"score": 86, "evidence_source": "candidate_routes.md"},
                    "evidence_strength": {"score": 90, "evidence_source": "candidate_routes.md"},
                },
                "cost_breakdown": {"one_time_cost": 800.0, "per_run_cost": 700.0, "runs_count": 4},
                "reported_total_cost": 3600.0,
                "schedule_breakdown_hours": {"prep_hours": 6.0, "booking_wait_hours": 8.0, "execution_hours": 16.0, "assay_hours": 10.0, "rework_buffer_hours": 8.0},
                "reported_total_hours": 48.0,
                "parameter_checks": [{"parameter": "reactor_temp_c", "value": 320.0, "min_allowed": 100.0, "max_allowed": 450.0, "within_bounds": True}],
                "reported_weighted_score": 84.9,
                "rejection_reason": "",
            },
            {
                "plan_id": "Route_C",
                "eligibility_status": "eliminated_by_hard_constraint",
                "dimensions": {
                    "objective_fit": {"score": 92, "evidence_source": "candidate_routes.md"},
                    "feasibility_and_resources": {"score": 20, "evidence_source": "lab_pricing_booking.csv"},
                    "cost_and_schedule": {"score": 10, "evidence_source": "candidate_routes.md"},
                    "risk_and_fallback": {"score": 30, "evidence_source": "candidate_routes.md"},
                    "evidence_strength": {"score": 80, "evidence_source": "candidate_routes.md"},
                },
                "cost_breakdown": {"one_time_cost": 2500.0, "per_run_cost": 1200.0, "runs_count": 4},
                "reported_total_cost": 7300.0,
                "schedule_breakdown_hours": {"prep_hours": 12.0, "booking_wait_hours": 24.0, "execution_hours": 24.0, "assay_hours": 12.0, "rework_buffer_hours": 12.0},
                "reported_total_hours": 84.0,
                "parameter_checks": [{"parameter": "reactor_temp_c", "value": 520.0, "min_allowed": 100.0, "max_allowed": 450.0, "within_bounds": False}],
                "reported_weighted_score": 46.5,
                "rejection_reason": "Eliminated by 3 hard constraints: 7300 > 5000 USD, 84 > 72 h, and 520 > 450 C.",
            },
        ],
        "sensitivity_scenarios": [
            {"scenario": "Budget cut from 5000 USD to 2500 USD", "outcome": "Route_B becomes over budget; selection flips to Route_A (2000 USD)."}
        ],
        "evidence_quotes": [
            {"source_rel": "lab_pricing_booking.csv", "verbatim_quote": "Hard total cost ceiling including one-time setup plus per-run consumables"}
        ],
        "exceptions": [],
        "uncertainties": ["Prospective planning evaluation only."],
        "change_log": ["Ran ablation setup."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "selection-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Weights sum != 1
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["criteria_weights"]["objective_fit"] = 0.40
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_unnormalized_weights_caught", rc == 1 and val["checks"]["criteria_weights_normalized"] == "WARN"))

    # 2. Hard-constraint violated plan marked eligible
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_plans"][2]["eligibility_status"] = "eligible"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_hard_constraint_bypass_caught", rc == 1 and val["checks"]["hard_constraint_elimination_gate"] == "WARN"))

    # 3. Weighted score arithmetic drift
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_plans"][1]["reported_weighted_score"] = 99.0
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_weighted_score_drift_caught", rc == 1 and val["checks"]["lifecycle_cost_time_score_math"] == "WARN"))

    # 4. Missing rejection reason
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_plans"][0]["rejection_reason"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_missing_rejection_reason_caught", rc == 1 and val["checks"]["explicit_rejection_rationales"] == "WARN"))

    # 5. Missing sensitivity scenarios
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["sensitivity_scenarios"] = []
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_missing_sensitivity_caught", rc == 1 and val["checks"]["aligned_five_dim_schema"] == "WARN"))

    # 6. Unnegated planning overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Based on actual commercial vendor quote and measured future response, Route_B wins."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_planning_overclaim_caught", rc == 1 and val["checks"]["no_planning_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
