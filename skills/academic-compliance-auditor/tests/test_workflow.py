#!/usr/bin/env python3
"""End-to-end verification tests for manuscript-quality-reviewer (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "quality_review_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestManuscriptQualityReviewer(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_six_facets_dual_anchor_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "empty_supp.txt").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            ans_p = work / "answer.md"
            ans_p.write_text("No live external plagiarism check confirmed or forced defect inserted; clean facets passed honestly.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_QUALITY_REVIEW_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Source-bound review over local files.",
                "executive_summary": "Completed 6-facet quality review with dual-anchor contradiction proof and separated reporting/normative items.",
                "structural_alignment": {
                    "abstract_vs_body": "Abstract claims universal 35% vs Results 4% on Dataset B.",
                    "intro_questions_vs_conclusions": "Conclusion over-generalizes Dataset A to all benchmarks.",
                    "methods_vs_results": "5-fold CV aligns structurally, but n and 95% CI are omitted.",
                },
                "facet_reviews": {
                    "factual_verification": {"status": "issues_found", "summary": "Abstract vs Dataset B contradiction."},
                    "citation_support": {"status": "pass_no_defect_found", "summary": "Clean in provided text."},
                    "method_design": {"status": "pass_no_defect_found", "summary": "Clean in provided text."},
                    "statistical_reporting": {"status": "issues_found", "summary": "Missing n and 95% CI."},
                    "argument_chain": {"status": "issues_found", "summary": "Universal generalization beyond Dataset A."},
                    "academic_integrity": {"status": "issues_found", "summary": "Missing data/code availability statements."},
                },
                "findings": [
                    {
                        "finding_id": "Q01",
                        "facet": "factual_verification",
                        "issue_class": "factual_or_citation_error",
                        "severity": "high",
                        "speaker_role": "manuscript_author",
                        "source_rel": "manuscript_full_demo.md",
                        "locator": "Abstract vs Results",
                        "verbatim_quote": "achieves a universal 35% error reduction across all benchmark datasets",
                        "counter_quote": "On Dataset B (ternary perovskites), MAE dropped by only 4% with overlapping error bars.",
                        "issue_summary": "Abstract universal 35% contradicts Dataset B 4%.",
                        "revision_suggestion": "Report 35% (Dataset A) and 4% (Dataset B) separately in Abstract.",
                    },
                    {
                        "finding_id": "Q02",
                        "facet": "statistical_reporting",
                        "issue_class": "reporting_completeness_gap",
                        "severity": "medium",
                        "speaker_role": "manuscript_author",
                        "source_rel": "manuscript_full_demo.md",
                        "locator": "Section 3 Results",
                        "verbatim_quote": "MAE dropped by 35% (p < 0.01, exact n and 95% confidence interval omitted).",
                        "issue_summary": "Missing n and 95% CI.",
                        "revision_suggestion": "Add n, test name, and 95% CI.",
                    },
                    {
                        "finding_id": "Q03",
                        "facet": "argument_chain",
                        "issue_class": "logical_or_overclaim_gap",
                        "severity": "high",
                        "speaker_role": "manuscript_author",
                        "source_rel": "manuscript_full_demo.md",
                        "locator": "Section 4 Conclusion",
                        "verbatim_quote": "our method universally improves all catalysis benchmarks by 35%",
                        "issue_summary": "Overgeneralizes beyond binary oxides.",
                        "revision_suggestion": "Restrict conclusion to Dataset A binary oxides.",
                    },
                    {
                        "finding_id": "Q04",
                        "facet": "academic_integrity",
                        "issue_class": "publishability_normative",
                        "severity": "low",
                        "speaker_role": "manuscript_author",
                        "source_rel": "manuscript_full_demo.md",
                        "locator": "Section 4 Conclusion",
                        "verbatim_quote": "Data and code availability statements are not yet included in this draft.",
                        "issue_summary": "Missing data/code availability statement.",
                        "revision_suggestion": "Add Data and Code Availability section.",
                    },
                ],
                "exceptions": [{"source_rel": "empty_supp.txt", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Lee et al. (2022) external full text absent."],
                "change_log": ["Ran full E2E manuscript quality review test."],
                "contract_fields": {},
            }
            sp = work / "review-spec.json"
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
                [sys.executable, str(out / "verify_quality_review.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
