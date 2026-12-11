#!/usr/bin/env python3
"""Deterministic 6-probe ablation suite for experimental-plan-architect (v1.0.1)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "plan_gen_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _make_clean_spec() -> dict:
    return {
        "case_id": "DEMO_PLAN_ARCH_001",
        "status": "answered",
        "scope_boundary": "Prospective experimental plan refined against provided resource contract; not claimed as actual executed labs, live vendor quotes, formal EHS sign-offs, or measured future experimental responses.",
        "executive_summary": "Refined v1 draft into a 14.0 h, 945.0 USD v2 protocol strictly within the 650 degC TF-800 furnace limit, 1200 USD budget cap, and 18 h schedule cap, with dark blank and P25 positive controls plus quantitative stop-loss fallbacks.",
        "plan_version": "v2_refined",
        "hypotheses_and_variables": [
            {
                "variable_name": "calcination_temperature",
                "role": "independent",
                "operational_definition": "Furnace soak temperature for 2 h under N2",
                "measurement_method": "Type-K calibrated furnace thermocouple",
                "unit": "degC",
                "levels_or_range": "450, 500, 550"
            },
            {
                "variable_name": "degradation_rate_k_app",
                "role": "dependent",
                "operational_definition": "Apparent first-order Methylene Blue decay slope -d(ln C/C0)/dt over 0-60 min",
                "measurement_method": "UV-Vis absorbance at 664 nm every 10 min",
                "unit": "min^-1"
            }
        ],
        "controls": [
            {
                "control_id": "CTRL_DARK_01",
                "control_type": "blank",
                "description": "30 min dark equilibration without light across all catalyst batches",
                "confounder_ruled_out": "Physical dye adsorption mistaken for photocatalytic degradation"
            },
            {
                "control_id": "CTRL_P25_01",
                "control_type": "positive",
                "description": "Commercial Evonik P25 TiO2 benchmark assayed under identical irradiance",
                "confounder_ruled_out": "Lamp irradiance drift or reactor optical misalignment"
            },
            {
                "control_id": "CTRL_PHOTOLYSIS_01",
                "control_type": "negative",
                "description": "Illuminated 10 mg/L Methylene Blue solution with no catalyst",
                "confounder_ruled_out": "Direct photolysis of Methylene Blue independent of catalyst"
            }
        ],
        "equipment_and_materials": [
            {"item_name": "Tube Furnace TF-800", "spec_or_range": "650 degC max soak; 5 degC/min max ramp", "substitutable": False},
            {"item_name": "UV-Vis Spectrophotometer UV-2600", "spec_or_range": "200-900 nm; 1 cm quartz cuvette", "substitutable": True},
            {"item_name": "Nitrogen Physisorption BET Analyzer", "spec_or_range": "77 K degas 200 degC", "substitutable": False}
        ],
        "protocol_steps": [
            {"step_id": "ST01", "stage": "Synthesis", "action": "Calcine 3 temperature levels (450, 500, 550 degC) in TF-800", "equipment_used": "Tube Furnace TF-800", "duration_hours": 6.0, "readout_or_gate": "Thermocouple drift <= +/-3 degC"},
            {"step_id": "ST02", "stage": "Characterization", "action": "Run BET surface area on 6 representative catalyst batches (n=2/level)", "equipment_used": "Nitrogen Physisorption BET Analyzer", "duration_hours": 4.0, "readout_or_gate": "BET multipoint R^2 >= 0.999"},
            {"step_id": "ST03", "stage": "Activity_Assay", "action": "Execute 30 min dark equilibration and 60 min solar UV-Vis kinetic assay with P25 and photolysis controls", "equipment_used": "UV-Vis Spectrophotometer UV-2600", "duration_hours": 4.0, "readout_or_gate": "Dark adsorption loss < 10pct; P25 k_app within +/-15pct historical range"}
        ],
        "cost_items": [
            {"item": "Tube Furnace TF-800 booking (6 h)", "qty": 6, "unit_cost": 45.0},
            {"item": "UV-2600 booking (4 h)", "qty": 4, "unit_cost": 35.0},
            {"item": "BET surface area analysis (6 samples)", "qty": 6, "unit_cost": 60.0},
            {"item": "TiO2-Cu Precursor Reagent Kit (1 batch)", "qty": 1, "unit_cost": 120.0},
            {"item": "Methylene Blue Analytical Standard (1 kit)", "qty": 1, "unit_cost": 55.0}
        ],
        "reported_total_cost": 945.0,
        "budget_cap": 1200.0,
        "reported_total_hours": 14.0,
        "deadline_hours": 18.0,
        "parameter_domains": [
            {"parameter": "calcination_temperature_top", "target_value": 550.0, "min_allowed": 350.0, "max_allowed": 650.0, "unit": "degC", "basis_source": "equipment_manual"},
            {"parameter": "dark_equilibration_time", "target_value": 30.0, "min_allowed": 15.0, "max_allowed": 60.0, "unit": "min", "basis_source": "pilot_data"}
        ],
        "risk_and_fallbacks": [
            {
                "failure_mode": "Anatase-to-rutile collapse or sintering at 550 degC",
                "stop_loss_criterion": "BET surface area drops > 35pct vs 450 degC batch (82 m^2/g baseline)",
                "fallback_path": "Halt 550 degC repeat, insert 475 degC intermediate level, and slow furnace ramp from 5 to 2 degC/min"
            },
            {
                "failure_mode": "Excessive dark dye adsorption masking kinetic fit",
                "stop_loss_criterion": "Dark adsorption uptake exceeds 20pct at 30 min",
                "fallback_path": "Extend dark equilibration to 60 min and halve catalyst loading from 0.5 to 0.25 g/L"
            }
        ],
        "revision_deltas": [
            {"from_version": "v1_draft", "to_version": "v2_refined", "change_summary": "Reduced max calcination from 750 to 550 degC; trimmed BET from 15 to 6 samples and furnace from 16 to 6 h", "constraint_driver": "TF-800 650 degC ceiling, 1200 USD budget cap, and 18 h turnaround cap"}
        ],
        "expert_confirmations_required": [
            "Core facility scheduling sign-off for TF-800 and BET slots",
            "Lab EHS check on furnace N2 purge and exhaust vent before heating"
        ],
        "evidence_quotes": [
            {
                "source_rel": "draft_plan_v1.md",
                "verbatim_quote": "Tube Furnace TF-800 has an absolute maximum operating ceiling of 650 degC.",
                "supports": "Hardware temperature ceiling driving v1->v2 setpoint trim"
            }
        ],
        "exceptions": [],
        "uncertainties": [
            "Prospective planning scenario only; actual lab booking confirmation and live reagent quotes remain required."
        ],
        "change_log": ["Refined draft_plan_v1.md against resource_booking_contract.csv into v2_refined."],
        "contract_fields": {}
    }


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="plan_arch_ablation_") as td:
        tmp = pathlib.Path(td)
        work = tmp / "work"
        out = tmp / "out"
        p_init = _run([
            sys.executable, str(ENGINE), "init",
            "--case", str(DEMO_DIR / "sample-case.json"),
            "--input", str(DEMO_DIR),
            "--work", str(work),
            "--output", str(out),
        ])
        if p_init.returncode != 0:
            print("INIT FAILED:", p_init.stdout, p_init.stderr)
            return 1

        clean = _make_clean_spec()
        spec_clean = work / "spec_clean.json"
        spec_clean.write_text(json.dumps(clean, indent=2), encoding="utf-8")
        p_base = _run([
            sys.executable, str(ENGINE), "build",
            "--spec", str(spec_clean),
            "--case", str(DEMO_DIR / "sample-case.json"),
            "--input", str(DEMO_DIR),
            "--index", str(work / "material-index.json"),
            "--work", str(work),
            "--output", str(out),
            "--strict",
        ])
        if p_base.returncode != 0:
            print("BASELINE FAILED:", p_base.stdout, p_base.stderr)
            return 1

        probes = [
            ("missing_variable_unit", "operationalized_variables", lambda s: s["hypotheses_and_variables"][0].update({"unit": "", "operational_definition": ""})),
            ("control_missing_confounder", "confounder_mapped_controls", lambda s: s["controls"][0].update({"confounder_ruled_out": ""})),
            ("budget_cap_and_math_drift", "budget_and_schedule_arithmetic", lambda s: (s["cost_items"].append({"item": "Extra cryo run", "qty": 10, "unit_cost": 50.0}), s.update({"reported_total_cost": 945.0}))),
            ("param_outside_domain", "finite_parameter_domains", lambda s: s["parameter_domains"][0].update({"target_value": 750.0})),
            ("vague_safety_fallback", "concrete_risk_and_stop_loss", lambda s: s["risk_and_fallbacks"][0].update({"fallback_path": "be careful"})),
            ("unnegated_planning_overclaim", "no_planning_overclaim_guard", lambda s: s.update({"executive_summary": "The plan delivered a measured future experimental response with signed safety approval."})),
        ]

        passed = 0
        for name, check_key, mutator in probes:
            bad = copy.deepcopy(clean)
            mutator(bad)
            sp = work / f"spec_{name}.json"
            pout = tmp / f"out_{name}"
            sp.write_text(json.dumps(bad, indent=2), encoding="utf-8")
            proc = _run([
                sys.executable, str(ENGINE), "build",
                "--spec", str(sp),
                "--case", str(DEMO_DIR / "sample-case.json"),
                "--input", str(DEMO_DIR),
                "--index", str(work / "material-index.json"),
                "--work", str(work),
                "--output", str(pout),
                "--strict",
            ])
            val = json.loads((pout / "validation.json").read_text(encoding="utf-8"))
            ok = (proc.returncode != 0) and (val["checks"].get(check_key) == "WARN")
            print(f"PROBE {name:30s} -> {'PASS' if ok else 'FAIL'} (rc={proc.returncode}, {check_key}={val['checks'].get(check_key)})")
            if ok:
                passed += 1

        print(f"ABLATION SUMMARY: {passed}/{len(probes)} PASS")
        return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
