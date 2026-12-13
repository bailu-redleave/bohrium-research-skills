#!/usr/bin/env python3
"""v3.0 unit tests for scientific-data-cleaner: expanded mojibake/zero-width/x10^ repair,
ISO date normalization & ambiguity flagging, Greek/micro declared unit alias matching,
fault breakdown, and cross-table primary-key reconciliation."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import csv
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / "scripts" / "clean_engine.py"


class TestCleanerV3(unittest.TestCase):
    def test_v3_mojibake_sci_dates_unit_alias_and_cross_table_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "CLN_V3"}), encoding="utf-8")
            (inp / "table_a.csv").write_text(
                "sample_id,obs_date,conc,note\n"
                "S01,2025/03/15,1.5 × 10^-1 ug/mL,ok\n"
                "S02,15-Apr-2025,2.0 \u03bcg/mL,greek_mu\n"
                "S03,03/04/2025,0,true_zero\n"
                "S04,2025.05.01,<LOD,below\n"
                "S05,2025-06-01,\u200b-999,zwsp_sentinel\n",
                encoding="utf-8",
            )
            (inp / "table_b.csv").write_text(
                "sample_id,site\n"
                "S01,LabA\n"
                "S02,LabA\n"
                "S99,LabB\n",
                encoding="utf-8",
            )
            r1 = subprocess.run(
                [sys.executable, "-B", str(ENGINE), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)],
                capture_output=True, text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            spec = {
                "case_id": "CLN_V3",
                "scope_boundary": "Published aggregate table transcriptions only; never impute missing values.",
                "table_rules": [
                    {
                        "table_rel": "table_a.csv",
                        "primary_key_columns": ["sample_id"],
                        "dedup_policy": {"enabled": True, "keep": "most_complete", "normalize_key": True},
                        "column_rules": [
                            {"column": "obs_date", "role": "date"},
                            {"column": "conc", "role": "numeric_metric", "target_unit": "mg/L", "unit_conversions": {"µg/mL": 1.0}},
                        ],
                    },
                    {
                        "table_rel": "table_b.csv",
                        "primary_key_columns": ["sample_id"],
                        "dedup_policy": {"enabled": True, "keep": "most_complete", "normalize_key": True},
                        "column_rules": [],
                    },
                ],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            r2 = subprocess.run(
                [
                    sys.executable, "-B", str(ENGINE), "build",
                    "--spec", str(sp), "--case", str(inp / "case.json"), "--input", str(inp),
                    "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)

            with (out / "cleaned" / "table_a_cleaned.csv").open("r", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            by_id = {r["sample_id"]: r for r in rows}
            self.assertEqual(by_id["S01"]["obs_date"], "2025-03-15")
            self.assertAlmostEqual(float(by_id["S01"]["conc"]), 0.15, places=6)
            self.assertEqual(by_id["S02"]["obs_date"], "2025-04-15")
            self.assertAlmostEqual(float(by_id["S02"]["conc"]), 2.0, places=6)
            self.assertEqual(by_id["S03"]["obs_date_qc_flag"], "AMBIGUOUS_DATE")
            self.assertEqual(by_id["S03"]["conc"], "0")
            self.assertEqual(by_id["S04"]["conc"], "")
            self.assertEqual(by_id["S04"]["conc_status"], "below_LOD")
            self.assertEqual(by_id["S05"]["conc"], "")
            self.assertEqual(by_id["S05"]["conc_status"], "invalid_sentinel")

            qs = json.loads((out / "quality-summary.json").read_text(encoding="utf-8"))
            self.assertIn("audit_action_breakdown", qs)
            self.assertEqual(len(qs["cross_table_key_audit"]), 1)
            self.assertEqual(qs["cross_table_key_audit"][0]["shared_keys"], 2)


if __name__ == "__main__":
    unittest.main()
