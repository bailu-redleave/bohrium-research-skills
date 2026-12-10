#!/usr/bin/env python3
"""End-to-end verification tests for experimental-plan-selector (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "selector_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestExperimentalPlanSelector(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_init_build_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "corrupt_quote.csv").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            ans_p = work / "answer.md"
            ans_p.write_text("Planning scenarios are not claimed as actual executed labs, live commercial vendor quotes, signed safety approvals, or measured future responses.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_PLAN_SELECTOR_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Prospective aligned comparison only.",
                "executive_summary": "Eliminated Route_C and selected Route_B (84.9) over Route_A (74.55); quarantined corrupt_quote.csv.",
                "criteria_weights": {
                    "objective_fit": 0.25,
                    "feasibility_and_resources": 0.25,
                    "cost_and_schedule": 0.20,
                    "risk_and_fallback": 0.15,
                    "evidence_strength": 0.15,
                },
                "hard_constraints": {"budget_cap": 5000.0, "deadline_hours": 72.0},
                "selected_plan_id": "Route_B",
                "selection_rationale": "Route_B leads eligible routes on aligned score (84.9 vs 74.55).",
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
                        "rejection_reason": "Lower precision and evidence strength than Route_B.",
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
                        "rejection_reason": "Eliminated by budget, schedule, and temperature hard limits.",
                    },
                ],
                "sensitivity_scenarios": [{"scenario": "Budget reduced to 2500 USD", "outcome": "Flips selection to Route_A."}],
                "evidence_quotes": [{"source_rel": "lab_pricing_booking.csv", "verbatim_quote": "Hard total cost ceiling including one-time setup plus per-run consumables"}],
                "exceptions": [{"source_rel": "corrupt_quote.csv", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Prospective planning comparison only."],
                "change_log": ["Ran E2E selector test."],
                "contract_fields": {},
            }
            sp = work / "selection-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_selection.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
