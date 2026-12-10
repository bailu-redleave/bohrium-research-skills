#!/usr/bin/env python3
"""End-to-end verification tests for paper-data-standardizer (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "paper_clean_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestPaperDataStandardizer(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_init_build_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "corrupt_table.csv").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            ans_p = work / "answer.md"
            ans_p.write_text("Organizer fixtures are not original author raw experimental data; unit conversion does not resolve scientific conflicts.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_PAPER_CLEAN_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Literature-extracted records only.",
                "executive_summary": "Standardized 5 rows (R01-R04), merged duplicate ROW02, preserved 60 C ROW03, kept ROW04 null, and queued ROW05.",
                "cleaning_rules": [
                    {"rule_id": "R01", "priority": 1, "category": "unit_conversion", "formula_or_action": "S/cm * 1000 = mS/cm", "failure_condition": "Queue unknown"},
                    {"rule_id": "R02", "priority": 2, "category": "missing_policy", "formula_or_action": "Keep empty as null", "failure_condition": "None"},
                    {"rule_id": "R03", "priority": 3, "category": "deduplication", "formula_or_action": "Context-bound duplicate merge", "failure_condition": "Keep separate"},
                    {"rule_id": "R04", "priority": 4, "category": "escalation", "formula_or_action": "Queue unknown units", "failure_condition": "Never coerce"},
                ],
                "field_mappings": [{"raw_column": "raw_value", "canonical_field": "ionic_conductivity", "rationale": "Standard column"}],
                "cleaned_records": [
                    {"row_id": "ROW01", "source_paper_id": "P01", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 0.00125, "raw_unit": "S/cm", "normalized_value": 1.25, "target_unit": "mS/cm", "conversion_factor": 1000.0, "conversion_offset": 0.0, "row_status": "standardized", "rule_ids_applied": ["R01"]},
                    {"row_id": "ROW02", "source_paper_id": "P01", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 1.25, "raw_unit": "mS/cm", "normalized_value": 1.25, "target_unit": "mS/cm", "row_status": "duplicate_extraction_merged", "rule_ids_applied": ["R03"]},
                    {"row_id": "ROW03", "source_paper_id": "P01", "condition_context": "60C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 3.40, "raw_unit": "mS/cm", "normalized_value": 3.40, "target_unit": "mS/cm", "row_status": "standardized", "rule_ids_applied": ["R01"]},
                    {"row_id": "ROW04", "source_paper_id": "P01", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": None, "raw_unit": "", "normalized_value": None, "target_unit": "mS/cm", "row_status": "kept_missing_null", "rule_ids_applied": ["R02"]},
                    {"row_id": "ROW05", "source_paper_id": "P02", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 4.2, "raw_unit": "arb_unit_X", "normalized_value": None, "target_unit": "mS/cm", "row_status": "human_review_unknown_unit", "rule_ids_applied": ["R04"]},
                ],
                "merge_decisions": [
                    {"merge_type": "duplicate_extraction", "canonical_row_id": "ROW01", "merged_row_ids": ["ROW01", "ROW02"], "rationale": "Same P01 25C measurement."},
                    {"merge_type": "replicate_kept_separate", "canonical_row_id": "ROW03", "merged_row_ids": ["ROW03"], "rationale": "Distinct 60C condition."},
                ],
                "human_review_queue": [
                    {"row_id": "ROW05", "issue_type": "unknown_unit", "reason": "arb_unit_X unknown", "recommended_action": "Inspect P02."}
                ],
                "evidence_quotes": [{"source_rel": "source_paper_p1.md", "verbatim_quote": "exhibited 1.25 mS/cm (0.00125 S/cm) ionic conductivity"}],
                "exceptions": [{"source_rel": "corrupt_table.csv", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Unknown unit queued for human confirmation."],
                "change_log": ["Ran full E2E paper cleaning test."],
                "contract_fields": {},
            }
            sp = work / "clean-spec.json"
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
                [sys.executable, str(out / "verify_paper_cleaning.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
