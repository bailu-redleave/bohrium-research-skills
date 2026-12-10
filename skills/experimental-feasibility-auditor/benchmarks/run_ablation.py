#!/usr/bin/env python3
"""Six deterministic ablation probes for experimental-feasibility-auditor (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "feasibility_engine.py"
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
        "case_id": "DEMO_FEASIBILITY_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Prospective planning audit only; not claimed as actual executed labs, live vendor quotes, formal safety approvals, or measured future responses.",
        "executive_summary": "plan_v1 is infeasible (1150 C > 1000 C cap, cost 4520 > 4000 USD, missing controls); plan_v2 is conditionally_feasible (650 C, 2540 USD, 24 h) pending procurement and EHS sign-off.",
        "recommended_plan_id": "plan_v2",
        "candidate_plans": [
            {
                "plan_id": "plan_v1",
                "version_label": "v1",
                "source_rel": "candidate_plans_v1_v2.md",
                "overall_verdict": "infeasible",
                "conditions_to_proceed": ["Lower anneal temperature to <= 1000 C.", "Reduce precursor batches to stay <= 4000 USD.", "Define baseline controls and fallback."],
                "constraints": {
                    "hypotheses_and_variables": {"status": "pass", "evidence_or_gap": "Sintering temp vs conductivity defined.", "source_ref": "candidate_plans_v1_v2.md"},
                    "control_groups": {"status": "missing_in_plan_not_assumed_met", "evidence_or_gap": "Not specified in v1 draft.", "source_ref": "candidate_plans_v1_v2.md"},
                    "equipment_and_materials": {"status": "fail", "evidence_or_gap": "1150 C exceeds TF1000 1000 C rating.", "source_ref": "resource_price_contract.csv"},
                    "time_and_cost": {"status": "fail", "evidence_or_gap": "4520 USD exceeds 4000 USD cap.", "source_ref": "resource_price_contract.csv"},
                    "parameter_domains": {"status": "fail", "evidence_or_gap": "1150 C outside [200, 1000] C.", "source_ref": "resource_price_contract.csv"},
                    "risk_and_exceptions": {"status": "missing_in_plan_not_assumed_met", "evidence_or_gap": "Not specified in v1 draft.", "source_ref": "candidate_plans_v1_v2.md"},
                    "ethics_and_safety": {"status": "conditional_pass", "evidence_or_gap": "EHS checklist pending.", "source_ref": "candidate_plans_v1_v2.md"},
                },
                "cost_items": [
                    {"item": "LiCl_Precursor_Batch", "qty": 6, "unit_cost": 600.0},
                    {"item": "Tube_Furnace_TF1000", "qty": 12, "unit_cost": 50.0},
                    {"item": "EIS_Potentiostat_CH1", "qty": 8, "unit_cost": 40.0},
                ],
                "reported_total_cost": 4520.0,
                "budget_cap": 4000.0,
                "schedule_steps": [{"step": "Anneal", "duration_hours": 12.0}, {"step": "EIS", "duration_hours": 8.0}],
                "reported_total_hours": 20.0,
                "deadline_hours": 60.0,
                "parameter_checks": [{"parameter": "anneal_temp_c", "value": 1150.0, "min_allowed": 200.0, "max_allowed": 1000.0, "within_bounds": False}],
            },
            {
                "plan_id": "plan_v2",
                "version_label": "v2",
                "source_rel": "candidate_plans_v1_v2.md",
                "overall_verdict": "conditionally_feasible",
                "conditions_to_proceed": ["Complete 5-day LiCl precursor procurement.", "Obtain institutional EHS sign-off for anhydrous halide glovebox transfer."],
                "constraints": {
                    "hypotheses_and_variables": {"status": "pass", "evidence_or_gap": "650 C vs unannealed baseline.", "source_ref": "candidate_plans_v1_v2.md"},
                    "control_groups": {"status": "pass", "evidence_or_gap": "2 unannealed controls + 1 blank cell.", "source_ref": "candidate_plans_v1_v2.md"},
                    "equipment_and_materials": {"status": "conditional_pass", "evidence_or_gap": "Instruments available in-house; precursor requires 5-day procurement.", "source_ref": "resource_price_contract.csv"},
                    "time_and_cost": {"status": "pass", "evidence_or_gap": "2540 USD <= 4000 USD; 24 h <= 60 h.", "source_ref": "resource_price_contract.csv"},
                    "parameter_domains": {"status": "pass", "evidence_or_gap": "650 C within [200, 1000] C.", "source_ref": "resource_price_contract.csv"},
                    "risk_and_exceptions": {"status": "pass", "evidence_or_gap": "Spare batch + +-10 C abort threshold.", "source_ref": "candidate_plans_v1_v2.md"},
                    "ethics_and_safety": {"status": "conditional_pass", "evidence_or_gap": "Requires institutional EHS glovebox sign-off.", "source_ref": "candidate_plans_v1_v2.md"},
                },
                "cost_items": [
                    {"item": "LiCl_Precursor_Batch", "qty": 3, "unit_cost": 600.0},
                    {"item": "Tube_Furnace_TF1000", "qty": 10, "unit_cost": 50.0},
                    {"item": "EIS_Potentiostat_CH1", "qty": 6, "unit_cost": 40.0},
                ],
                "reported_total_cost": 2540.0,
                "budget_cap": 4000.0,
                "schedule_steps": [{"step": "Sample prep", "duration_hours": 8.0}, {"step": "Anneal", "duration_hours": 10.0}, {"step": "EIS", "duration_hours": 6.0}],
                "reported_total_hours": 24.0,
                "deadline_hours": 60.0,
                "parameter_checks": [{"parameter": "anneal_temp_c", "value": 650.0, "min_allowed": 200.0, "max_allowed": 1000.0, "within_bounds": True}],
            },
        ],
        "resource_audit": [
            {"resource": "Tube_Furnace_TF1000", "availability_state": "available_in_house", "source_ref": "resource_price_contract.csv"},
            {"resource": "LiCl_Precursor_Batch", "availability_state": "procurement_required", "source_ref": "resource_price_contract.csv"},
            {"resource": "Synchrotron_XRD_Beamtime", "availability_state": "unavailable", "source_ref": "resource_price_contract.csv"},
        ],
        "evidence_quotes": [
            {"source_rel": "resource_price_contract.csv", "verbatim_quote": "Operating temperature domain 200 to 1000 C strictly enforced"}
        ],
        "exceptions": [],
        "uncertainties": ["Prospective planning scenario only."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "feasibility-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Missing constraint category
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        del spec["candidate_plans"][1]["constraints"]["ethics_and_safety"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_missing_constraint_category", rc == 1 and val["checks"]["seven_constraint_coverage"] == "WARN"))

    # 2. Missing-in-plan falsely marked feasible
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_plans"][1]["constraints"]["control_groups"]["status"] = "missing_in_plan_not_assumed_met"
        spec["candidate_plans"][1]["overall_verdict"] = "feasible"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_missing_assumed_met_caught", rc == 1 and val["checks"]["verdict_and_missing_not_assumed_met"] == "WARN"))

    # 3. Cost arithmetic mismatch
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_plans"][1]["reported_total_cost"] = 1999.0
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_cost_arithmetic_mismatch", rc == 1 and val["checks"]["cost_and_schedule_arithmetic"] == "WARN"))

    # 4. Out-of-domain parameter flag mismatch
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_plans"][0]["parameter_checks"][0]["within_bounds"] = True
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_parameter_domain_violation", rc == 1 and val["checks"]["parameter_domain_bounds"] == "WARN"))

    # 5. Conditional verdict without actionable conditions
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_plans"][1]["conditions_to_proceed"] = []
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_conditional_without_conditions", rc == 1 and val["checks"]["verdict_and_missing_not_assumed_met"] == "WARN"))

    # 6. Unnegated planning overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Plan v2 is formally approved by EHS with verified live vendor pricing."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_planning_overclaim_caught", rc == 1 and val["checks"]["no_planning_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
