#!/usr/bin/env python3
"""Six deterministic ablation probes for research-proposal-architect (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "proposal_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_RESEARCH_PROPOSAL_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Prospective 18-month study plan bounded by local pilot_notes.md; ethics approval is pending and no planned experiments are claimed as completed.",
        "executive_summary": "Drafted 7-element editable research proposal addressing cross-center calibration shift (pilot ECE 0.031 -> 0.118) within 18 months and 110,000/120,000 CNY budget cap; ethics review remains pending.",
        "constraints": {
            "horizon_months": 18,
            "budget_cap": 120000.0,
            "currency": "CNY",
            "reported_total_cost": 110000.0,
            "team_and_data_bounds": "Local GPU server; Center A pilot n=420; Center C DUA pending.",
        },
        "seven_elements": {
            "background_and_gap": {
                "known": "Center A pilot ERM model reached AUROC 0.91 with internal ECE 0.031.",
                "unknown": "Whether domain-invariant calibration regularization keeps external ECE < 0.05 without losing >1.5pct AUROC.",
                "to_be_verified": "Controlled comparison of regularized vs ERM models on shifted cohorts.",
                "prose_markdown": "In local pilot data (n=420), baseline ERM achieved AUROC 0.91 and ECE 0.031 internally, but ECE degraded to 0.118 under distribution shift. This proposal tests targeted calibration regularization.",
            },
            "problem_definition": [
                {"rq_id": "RQ1", "question": "Does domain-invariant regularization reduce shifted-cohort ECE below 0.05?", "falsifiable_criterion": "Held-out ECE < 0.05 and AUROC >= 0.895."}
            ],
            "research_objectives": [
                {"obj_id": "OBJ1", "rq_id": "RQ1", "objective": "Evaluate calibration shift and validate regularization.", "metric_and_threshold": "ECE < 0.05, AUROC >= 0.895", "sample_or_control": "n=420 pilot + multi-center split vs ERM", "timepoint_month": 12}
            ],
            "technical_route": [
                {"step_id": "STEP1", "inputs": "Harmonized cohort table", "method": "5-fold shifted validation comparing ERM and regularized models", "outputs": "Calibration metrics & reliability diagrams", "dependencies": [], "critical_path": True}
            ],
            "stage_plan": [
                {"milestone_id": "M1", "stage_label": "Months 1-6", "start_month": 1, "end_month": 6, "deliverable": "Data schema & baseline ERM reproduction", "route_step_ids": ["STEP1"]},
                {"milestone_id": "M2", "stage_label": "Months 7-15", "start_month": 7, "end_month": 15, "deliverable": "Regularized calibration benchmark & sensitivity audit", "route_step_ids": ["STEP1"]},
            ],
            "risk_and_fallbacks": [
                {"risk_id": "R1", "category": "data_acquisition", "risk_description": "Center C DUA delay.", "trigger_signal": "DUA unsigned by Month 4", "impact_scope": "External validation cohort", "fallback_plan": "Run temporal leave-one-year-out shift split on Center A plus controlled covariate-shift stress tests.", "decision_point": "Month 4"},
                {"risk_id": "R2", "category": "ethics_compliance", "risk_description": "Pending IRB approval.", "trigger_signal": "IRB approval not issued by Month 3", "impact_scope": "Prospective clinical data extraction", "fallback_plan": "Restrict Phase 1 strictly to de-identified retrospective pilot records pending IRB sign-off.", "decision_point": "Month 3"},
            ],
            "expected_outcomes": [
                {"outcome_id": "OUT1", "outcome_type": "code_and_manuscript", "description": "Reproducible calibration benchmark and draft manuscript.", "verification_method": "Unit-tested script reproducing ECE/AUROC tables."}
            ],
        },
        "cost_items": [
            {"item": "Compute & encrypted storage", "qty": 1, "unit_cost": 50000.0, "amount": 50000.0},
            {"item": "Annotation QA & statistical audit", "qty": 1, "unit_cost": 60000.0, "amount": 60000.0},
        ],
        "alignment_matrix": [
            {"rq_id": "RQ1", "obj_id": "OBJ1", "route_step_ids": ["STEP1"], "milestone_ids": ["M1", "M2"], "outcome_id": "OUT1", "risk_ids": ["R1", "R2"]}
        ],
        "evidence_traceability": [
            {"claim_id": "EV1", "evidence_status": "verified_in_input", "source_rel": "pilot_notes.md", "verbatim_quote": "Expected Calibration Error (ECE) rose from 0.031 internally to 0.118 on a shifted test split"}
        ],
        "author_confirmations_required": [
            {"item_id": "AC1", "issue": "Center C DUA and IRB approval numbers pending.", "action": "Attach signed approvals before external data ingestion."}
        ],
        "proposal_draft_markdown": "",
        "exceptions": [],
        "uncertainties": ["Prospective study plan; Center C DUA and institutional ethics review are pending."],
        "change_log": ["Built synthetic 7-element proposal fixture."],
        "contract_fields": {},
    }


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    return in_dir, work, out, _baseline_spec()


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "proposal-spec.json"
    sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    r = _cli([
        "build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"),
        "--input", str(in_dir), "--index", str(work / "material-index.json"),
        "--work", str(work), "--output", str(out), "--strict",
    ])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # Probe 1: Unmapped objective
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["seven_elements"]["research_objectives"].append({"obj_id": "OBJ2", "rq_id": "RQ1", "objective": "Extra unmapped objective", "metric_and_threshold": "N/A", "sample_or_control": "N/A", "timepoint_month": 16})
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_unmapped_objective", rc != 0 and val["checks"]["element_alignment_closure"] == "WARN"))

    # Probe 2: Stage exceeds horizon_months
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["seven_elements"]["stage_plan"][1]["end_month"] = 24
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_schedule_overrun", rc != 0 and val["checks"]["schedule_and_budget_feasibility"] == "WARN"))

    # Probe 3: Budget exceeds budget_cap
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["cost_items"][0]["amount"] = 90000.0
        spec["constraints"]["reported_total_cost"] = 150000.0
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_budget_over_cap", rc != 0 and val["checks"]["schedule_and_budget_feasibility"] == "WARN"))

    # Probe 4: Vague fallback plan
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["seven_elements"]["risk_and_fallbacks"][0]["fallback_plan"] = "be careful"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_vague_risk_fallback", rc != 0 and val["checks"]["risk_triggers_and_fallbacks"] == "WARN"))

    # Probe 5: Fabricated quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["evidence_traceability"][0]["verbatim_quote"] = "AUROC reached 0.999 across 10,000 patients"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_fabricated_quote", rc != 0 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # Probe 6: Unnegated hype & false IRB approval
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "This world-leading breakthrough already has IRB approval granted."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_hype_and_irb_overclaim", rc != 0 and val["checks"]["no_hype_or_prospective_overclaim"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
