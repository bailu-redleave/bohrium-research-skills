#!/usr/bin/env python3
"""End-to-end verification tests for experimental-feasibility-auditor (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "feasibility_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestExperimentalFeasibilityAuditor(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_init_build_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "corrupt_sop.txt").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            ans_p = work / "answer.md"
            ans_p.write_text("Planning scenarios are not claimed as actual executed labs, live commercial vendor quotes, signed safety approvals, or measured future responses.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_FEASIBILITY_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Prospective planning feasibility audit only.",
                "executive_summary": "Audited plan_v1 (infeasible: 1150 C > 1000 C, 4520 > 4000 USD) vs plan_v2 (conditionally_feasible: 650 C, 2540 USD, 24 h).",
                "recommended_plan_id": "plan_v2",
                "candidate_plans": [
                    {
                        "plan_id": "plan_v1",
                        "version_label": "v1",
                        "source_rel": "candidate_plans_v1_v2.md",
                        "overall_verdict": "infeasible",
                        "conditions_to_proceed": ["Reduce temperature <= 1000 C and budget <= 4000 USD."],
                        "constraints": {
                            "hypotheses_and_variables": {"status": "pass", "evidence_or_gap": "Defined.", "source_ref": "candidate_plans_v1_v2.md"},
                            "control_groups": {"status": "missing_in_plan_not_assumed_met", "evidence_or_gap": "Missing in v1.", "source_ref": "candidate_plans_v1_v2.md"},
                            "equipment_and_materials": {"status": "fail", "evidence_or_gap": "Exceeds furnace rating.", "source_ref": "resource_price_contract.csv"},
                            "time_and_cost": {"status": "fail", "evidence_or_gap": "4520 > 4000 USD.", "source_ref": "resource_price_contract.csv"},
                            "parameter_domains": {"status": "fail", "evidence_or_gap": "1150 C > 1000 C.", "source_ref": "resource_price_contract.csv"},
                            "risk_and_exceptions": {"status": "missing_in_plan_not_assumed_met", "evidence_or_gap": "Missing in v1.", "source_ref": "candidate_plans_v1_v2.md"},
                            "ethics_and_safety": {"status": "conditional_pass", "evidence_or_gap": "EHS pending.", "source_ref": "candidate_plans_v1_v2.md"},
                        },
                        "cost_items": [
                            {"item": "LiCl", "qty": 6, "unit_cost": 600.0},
                            {"item": "Furnace", "qty": 12, "unit_cost": 50.0},
                            {"item": "EIS", "qty": 8, "unit_cost": 40.0},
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
                        "conditions_to_proceed": ["Complete 5-day precursor procurement.", "Obtain EHS glovebox sign-off."],
                        "constraints": {
                            "hypotheses_and_variables": {"status": "pass", "evidence_or_gap": "Defined.", "source_ref": "candidate_plans_v1_v2.md"},
                            "control_groups": {"status": "pass", "evidence_or_gap": "2 controls + blank.", "source_ref": "candidate_plans_v1_v2.md"},
                            "equipment_and_materials": {"status": "conditional_pass", "evidence_or_gap": "Precursor requires procurement.", "source_ref": "resource_price_contract.csv"},
                            "time_and_cost": {"status": "pass", "evidence_or_gap": "2540 <= 4000 USD; 24 h <= 60 h.", "source_ref": "resource_price_contract.csv"},
                            "parameter_domains": {"status": "pass", "evidence_or_gap": "650 C within [200, 1000] C.", "source_ref": "resource_price_contract.csv"},
                            "risk_and_exceptions": {"status": "pass", "evidence_or_gap": "Spare batch + +-10 C abort.", "source_ref": "candidate_plans_v1_v2.md"},
                            "ethics_and_safety": {"status": "conditional_pass", "evidence_or_gap": "EHS sign-off required.", "source_ref": "candidate_plans_v1_v2.md"},
                        },
                        "cost_items": [
                            {"item": "LiCl", "qty": 3, "unit_cost": 600.0},
                            {"item": "Furnace", "qty": 10, "unit_cost": 50.0},
                            {"item": "EIS", "qty": 6, "unit_cost": 40.0},
                        ],
                        "reported_total_cost": 2540.0,
                        "budget_cap": 4000.0,
                        "schedule_steps": [{"step": "Prep", "duration_hours": 8.0}, {"step": "Anneal", "duration_hours": 10.0}, {"step": "EIS", "duration_hours": 6.0}],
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
                "exceptions": [{"source_rel": "corrupt_sop.txt", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Prospective planning evaluation only."],
                "change_log": ["Ran full E2E feasibility audit test."],
                "contract_fields": {},
            }
            sp = work / "feasibility-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["quotes_grounded"], 1)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_feasibility.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
