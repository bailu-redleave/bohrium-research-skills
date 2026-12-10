#!/usr/bin/env python3
"""End-to-end verification tests for systematic-screening-auditor (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "screening_audit_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestSystematicScreeningAuditor(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_prisma_arbitration_fixture_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "search09_opinion_fixture.json").write_text(
                json.dumps([{"record_id": "FIX09", "title": "Search09 Conflicting Opinion Fixture", "opinion": "Disputes experimental protocol scope."}]),
                encoding="utf-8",
            )
            (in_dir / "empty_export.csv").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(m_idx["duplicate_clusters_count"], 1)
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            ans_p = work / "answer.md"
            ans_p.write_text("Finite local snapshot only; no live database search, global recall, or fabricated human expert review is claimed.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_PRISMA_SCREENING_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Finite local snapshot only.",
                "executive_summary": "Completed PRISMA closed-loop screening over 7 records with 1 duplicate merged, 2 included, 2 coded exclusions, and 2 pending human confirmation.",
                "protocol_config": {
                    "criteria_version": "v1.0",
                    "search_query": "halide solid electrolyte ionic conductivity",
                    "snapshot_sources": ["bibliographic_export.csv", "protocol_notes.md"],
                    "date_window": "2020-2025",
                    "inclusion_criteria": ["Primary experimental halide conductivity"],
                    "exclusion_reason_codes": {"EX_POP": "Wrong material", "EX_DESIGN": "Non-primary editorial", "EX_DUP": "Duplicate"},
                },
                "screening_decisions": [
                    {"record_id": "S01", "source_rel": "bibliographic_export.csv", "reviewer_a": "included", "reviewer_b": "included", "final_decision": "included", "reason_code": "", "evidence_quote": "measuring 1.1 mS/cm at 25 C in dry argon", "rationale": "Primary experimental EIS study."},
                    {"record_id": "S02", "source_rel": "bibliographic_export.csv", "reviewer_a": "duplicate_merged", "reviewer_b": "duplicate_merged", "final_decision": "duplicate_merged", "reason_code": "EX_DUP", "evidence_quote": "Duplicate database export of 10.1000/prs.001.", "rationale": "DOI duplicate of S01."},
                    {"record_id": "S03", "source_rel": "bibliographic_export.csv", "reviewer_a": "excluded", "reviewer_b": "excluded", "final_decision": "excluded", "reason_code": "EX_POP", "evidence_quote": "Aqueous zinc polymer gel", "rationale": "Wrong material system."},
                    {"record_id": "S04", "source_rel": "bibliographic_export.csv", "reviewer_a": "excluded", "reviewer_b": "excluded", "final_decision": "excluded", "reason_code": "EX_DESIGN", "evidence_quote": "Non-primary editorial commentary", "rationale": "Editorial commentary."},
                    {"record_id": "S05", "source_rel": "bibliographic_export.csv", "reviewer_a": "included", "reviewer_b": "excluded", "final_decision": "pending_human_confirmation", "reason_code": "", "evidence_quote": "DFT-only predicted conductivity", "rationale": "Disagreement escalated to researcher."},
                    {"record_id": "protocol_notes", "source_rel": "protocol_notes.md", "reviewer_a": "included", "reviewer_b": "included", "final_decision": "included", "reason_code": "", "evidence_quote": "Protocol v1.0 requires primary experimental", "rationale": "Protocol reference."},
                    {"record_id": "FIX09", "source_rel": "search09_opinion_fixture.json", "reviewer_a": "excluded", "reviewer_b": "pending_human_confirmation", "final_decision": "pending_human_confirmation", "reason_code": "", "evidence_quote": "Disputes experimental protocol scope", "rationale": "Explicitly labelled search09 input fixture."},
                ],
                "arbitration_log": [
                    {"record_id": "S05", "conflict_type": "computational_only", "reviewer_a": "included", "reviewer_b": "excluded", "final_decision": "pending_human_confirmation", "arbitration_rationale": "Deferred to researcher sign-off."},
                    {"record_id": "FIX09", "conflict_type": "labelled_input_fixture", "reviewer_a": "excluded", "reviewer_b": "pending_human_confirmation", "final_decision": "pending_human_confirmation", "arbitration_rationale": "Retained transparently as search09 fixture."},
                ],
                "prisma_counts_reported": {"identified": 7, "duplicates_removed": 1, "screened": 6, "included": 2, "excluded": 2, "pending_human_confirmation": 2},
                "exceptions": [{"source_rel": "empty_export.csv", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Borderline records require researcher sign-off."],
                "change_log": ["Completed full E2E PRISMA screening test."],
                "contract_fields": {},
            }
            sp = work / "screening-spec.json"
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
                [sys.executable, str(out / "verify_prisma_screening.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
