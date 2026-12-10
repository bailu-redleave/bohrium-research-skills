#!/usr/bin/env python3
"""End-to-end verification tests for citation-fact-auditor (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "fact_audit_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestCitationFactAuditor(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_six_facets_dual_quotes_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "empty_ref.txt").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            ans_p = work / "answer.md"
            ans_p.write_text("No live external Crossref lookup confirmed or forced defect inserted; clean facets are reported honestly.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_CITATION_AUDIT_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Source-bound audit strictly over provided local files.",
                "executive_summary": "Audited all 6 facets: caught unsupported Ref [1] overclaim and abstract-vs-table n=48 vs n=42 mismatch; clean facets marked pass_no_defect_found.",
                "facet_reviews": {
                    "factual_verification": {"status": "issues_found", "summary": "Abstract n=48 contradicts Table 1 n=42."},
                    "citation_support": {"status": "issues_found", "summary": "Ref [1] unsupported on 80 C/1000 cycles; Ref [2] indeterminate."},
                    "method_design": {"status": "pass_no_defect_found", "summary": "Clean in excerpt."},
                    "statistical_reporting": {"status": "pass_no_defect_found", "summary": "Clean in excerpt."},
                    "argument_chain": {"status": "issues_found", "summary": "Overgeneralizes Ref [1] 25 C findings to 80 C."},
                    "academic_integrity": {"status": "needs_human_verification", "summary": "COI/code links absent from short excerpt."},
                },
                "citation_checks": [
                    {
                        "check_id": "C01",
                        "claim_locator": "manuscript_draft.md §Section 2",
                        "cited_ref": "Smith et al. (2023) [1]",
                        "citation_exists_in_input": True,
                        "support_verdict": "unsupported",
                        "source_reliability_note": "Provided excerpt.",
                        "manuscript_source_rel": "manuscript_draft.md",
                        "manuscript_quote": "conclusively demonstrated stable 80 C high-temperature cycling over 1000 cycles",
                        "reference_source_rel": "cited_ref_smith2023.md",
                        "reference_quote": "cycled exclusively at 25 C room temperature for 300 cycles; high-temperature cycling above 40 C was not tested",
                        "rationale": "Source contradicts temperature and cycle count claimed.",
                    },
                    {
                        "check_id": "C02",
                        "claim_locator": "manuscript_draft.md §Section 2",
                        "cited_ref": "Chen et al. (2024) [2]",
                        "citation_exists_in_input": False,
                        "support_verdict": "indeterminate",
                        "source_reliability_note": "Absent from /input/.",
                        "rationale": "Cannot verify offline.",
                    },
                ],
                "findings": [
                    {
                        "finding_id": "F01",
                        "facet": "factual_verification",
                        "finding_type": "factual_error",
                        "severity": "high",
                        "speaker_role": "manuscript_author",
                        "source_rel": "manuscript_draft.md",
                        "locator": "Abstract vs Table 1",
                        "verbatim_quote": "We evaluated n = 48 solid-state cells",
                        "issue_summary": "n=48 in Abstract vs n=42 in Table 1.",
                        "revision_suggestion": "Account explicitly for the 6 excluded cells.",
                    },
                    {
                        "finding_id": "F02",
                        "facet": "citation_support",
                        "finding_type": "factual_error",
                        "severity": "high",
                        "speaker_role": "manuscript_author",
                        "source_rel": "manuscript_draft.md",
                        "locator": "Section 2",
                        "verbatim_quote": "conclusively demonstrated stable 80 C high-temperature cycling over 1000 cycles",
                        "issue_summary": "Unsupported attribution to Smith 2023 [1].",
                        "revision_suggestion": "Correct to 25 C / 300 cycles per [1].",
                    },
                    {
                        "finding_id": "F03",
                        "facet": "argument_chain",
                        "finding_type": "insufficient_evidence",
                        "severity": "medium",
                        "speaker_role": "manuscript_author",
                        "source_rel": "manuscript_draft.md",
                        "locator": "Section 2",
                        "verbatim_quote": "conclusively demonstrated stable 80 C high-temperature cycling",
                        "issue_summary": "Extrapolates 25 C study to 80 C.",
                        "revision_suggestion": "Limit claim to room temperature or cite an 80 C study.",
                    },
                ],
                "exceptions": [{"source_rel": "empty_ref.txt", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Ref [2] absent from local snapshot."],
                "change_log": ["Ran full E2E 6-facet citation audit test."],
                "contract_fields": {},
            }
            sp = work / "audit-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["quotes_grounded"], 5)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_citation_audit.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
