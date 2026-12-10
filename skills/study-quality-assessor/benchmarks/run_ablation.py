#!/usr/bin/env python3
"""Deterministic 6-probe ablation suite for study-quality-assessor (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "quality_eval_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _make_clean_spec() -> dict:
    return {
        "case_id": "DEMO_STUDY_QUALITY_001",
        "status": "answered",
        "scope_boundary": "Source-bound appraisal strictly over local files in /input/; makes no claim of live remote Crossref/EuropePMC coverage, global novelty/latest-publication completeness, fabricated full text, or formal peer review authority.",
        "executive_summary": "Appraised 2 local studies across 4 dimensions: STD_01 (full text) graded low due to 27.9pct unadjusted attrition and unblinded chart alerts; STD_02 (abstract/metadata snapshot only) honestly abstained as abstained_insufficient_evidence.",
        "search_and_corpus_scope": {
            "research_question": "Assess methodological quality and bias risk of supplied local sepsis biomarker studies.",
            "local_sources_covered": ["paper_01_fulltext.md", "paper_02_crossref_snapshot.json"],
            "import_state_notes": "Local organizer snapshot only; retained reference graph links STD_02 -> STD_01 locally.",
            "omissions_and_limits": ["STD_02 full text is paywalled and absent from /input/; bias and reporting checkpoints abstain."]
        },
        "studies": [
            {
                "study_id": "STD_01",
                "source_rel": "paper_01_fulltext.md",
                "study_type": "observational_cohort",
                "availability_status": "full_text_local",
                "overall_grade": "low",
                "grade_rationale": "One explicitly_present attrition bias flaw (27.9pct excluded without sensitivity analysis) plus one possibly_present partial reporting omission maps deterministically to low.",
                "quality_assessments": [
                    {
                        "item_id": "STD01_Q1",
                        "dimension": "study_design",
                        "checkpoint": "Prospective cohort eligibility and baseline exposure window",
                        "judgment": "Prospective enrollment of 240 adult ICU patients with standardized 2-hour baseline sampling is clearly specified.",
                        "bias_level": "no_indication",
                        "source_rel": "paper_01_fulltext.md",
                        "locator": "Section 2.1 (Cohort Design)",
                        "verbatim_quote": "We prospectively enrolled 240 adult ICU patients between January 2022 and December 2023 with standardized baseline biomarker assays taken within 2 hours of admission."
                    },
                    {
                        "item_id": "STD01_Q2",
                        "dimension": "evidence_sufficiency",
                        "checkpoint": "Primary effect size, confidence interval, and analyzed sample size",
                        "judgment": "Reports AUROC = 0.81 with 95pct CI (0.74-0.87) and explicit analyzed n = 173.",
                        "bias_level": "no_indication",
                        "source_rel": "paper_01_fulltext.md",
                        "locator": "Section 2.2 (Statistical Analysis & Outcomes)",
                        "verbatim_quote": "Primary 28-day mortality discrimination was evaluated via multivariable logistic regression reporting AUROC = 0.81 (95pct CI: 0.74-0.87, n = 173 analyzed patients)."
                    },
                    {
                        "item_id": "STD01_Q3",
                        "dimension": "bias_risk",
                        "checkpoint": "Attrition bias and missing-data sensitivity handling",
                        "judgment": "27.9pct loss to follow-up excluded via complete-case modeling with zero imputation or sensitivity checks, plus unblinded outcome adjudication.",
                        "bias_level": "explicitly_present",
                        "source_rel": "paper_01_fulltext.md",
                        "locator": "Section 3.1 (Attrition & Blinding Limitations)",
                        "verbatim_quote": "Of 240 enrolled patients, 67 (27.9pct) were lost to 28-day follow-up after hospital transfer and excluded from complete-case modeling without multiple imputation or sensitivity analysis."
                    },
                    {
                        "item_id": "STD01_Q4",
                        "dimension": "reporting_completeness",
                        "checkpoint": "STROBE checklist, COI disclosure, and analysis code availability",
                        "judgment": "STROBE items and grant/COI disclosure are documented, but analysis code is not deposited publicly.",
                        "bias_level": "possibly_present",
                        "source_rel": "paper_01_fulltext.md",
                        "locator": "Section 4 (Reporting & Availability)",
                        "verbatim_quote": "STROBE checklist items for eligibility, follow-up window, regression covariates, and funding disclosure (Institutional Grant #ICU-2022-08; authors declare no commercial conflict of interest) are reported in Table 1 and Appendix A; analysis code was not deposited publicly."
                    }
                ]
            },
            {
                "study_id": "STD_02",
                "source_rel": "paper_02_crossref_snapshot.json",
                "study_type": "observational_cohort",
                "availability_status": "abstract_or_metadata_only",
                "overall_grade": "abstained_insufficient_evidence",
                "grade_rationale": "Three of four checkpoints are insufficient_evidence because full recruitment criteria, missing-data handling, blinding, and calibration tables are absent from the local Crossref snapshot.",
                "quality_assessments": [
                    {
                        "item_id": "STD02_Q1",
                        "dimension": "study_design",
                        "checkpoint": "Design type and sample scope from local abstract",
                        "judgment": "Abstract states retrospective multicenter sample (n=410), but full recruitment criteria are absent locally.",
                        "bias_level": "possibly_present",
                        "source_rel": "paper_02_crossref_snapshot.json",
                        "locator": "abstract field",
                        "verbatim_quote": "In a retrospective multicenter sample of 410 emergency department visits, our rapid host-response score achieved AUROC 0.86 for 7-day ICU transfer."
                    },
                    {
                        "item_id": "STD02_Q2",
                        "dimension": "evidence_sufficiency",
                        "checkpoint": "Confidence intervals and calibration tables",
                        "judgment": "Abstract omits confidence intervals and calibration tables; cannot judge precision without full text.",
                        "bias_level": "insufficient_evidence",
                        "source_rel": "paper_02_crossref_snapshot.json",
                        "locator": "abstract field",
                        "verbatim_quote": "Full recruitment criteria, missing-data handling, blinding, and calibration tables appear only in the paywalled full text not included in this local import."
                    },
                    {
                        "item_id": "STD02_Q3",
                        "dimension": "bias_risk",
                        "checkpoint": "Selection, attrition, and blinding risk",
                        "judgment": "Abstained: missing-data handling and blinding are not present in local snapshot.",
                        "bias_level": "insufficient_evidence",
                        "source_rel": "paper_02_crossref_snapshot.json",
                        "locator": "abstract field",
                        "verbatim_quote": ""
                    },
                    {
                        "item_id": "STD02_Q4",
                        "dimension": "reporting_completeness",
                        "checkpoint": "Full STROBE reporting and data/code availability",
                        "judgment": "Abstained: full text unavailable in local organizer import.",
                        "bias_level": "insufficient_evidence",
                        "source_rel": "paper_02_crossref_snapshot.json",
                        "locator": "availability field",
                        "verbatim_quote": ""
                    }
                ]
            }
        ],
        "human_review_hooks": [
            {
                "study_id": "STD_01",
                "item_id": "STD01_Q3",
                "trigger_reason": "27.9pct loss to follow-up without sensitivity analysis and unblinded outcome adjudication",
                "reviewer_a_judgment": "explicitly_present",
                "reviewer_b_or_override_slot": "pending_second_rater",
                "adjudication_rule": "Second methodologist verifies whether transfer-out cohort differs systematically from retained patients if supplementary data are obtained.",
                "rubric_feedback_action": "Codify >=20pct unadjusted-attrition rule into observational cohort rubric v1.1."
            },
            {
                "study_id": "STD_02",
                "item_id": "STD02_Q3",
                "trigger_reason": "Paywalled full text unavailable locally (abstract_or_metadata_only)",
                "reviewer_a_judgment": "insufficient_evidence",
                "reviewer_b_or_override_slot": "pending_fulltext_acquisition",
                "adjudication_rule": "Re-open bias_risk and reporting_completeness only after institutional full text is deposited.",
                "rubric_feedback_action": "Preserve automatic abstention gate whenever availability_status != full_text_local."
            }
        ],
        "exceptions": [],
        "uncertainties": [
            "STD_02 is restricted to a local Crossref metadata/abstract snapshot; full-text methodological appraisal cannot be completed without the primary PDF."
        ],
        "change_log": [
            "Inventoried 2 local studies and built 4-dimension evidence-anchored quality appraisal."
        ],
        "contract_fields": {}
    }


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="study_quality_ablation_") as td:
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
            (
                "missing_reporting_dimension",
                "four_dimension_and_study_type_coverage",
                lambda s: s["studies"][0]["quality_assessments"].pop(3),
            ),
            (
                "invalid_bias_level_enum",
                "four_level_bias_classification",
                lambda s: s["studies"][0]["quality_assessments"][2].update({"bias_level": "moderate_risk"}),
            ),
            (
                "abstract_only_fake_pass",
                "honest_abstention_on_missing_evidence",
                lambda s: s["studies"][1]["quality_assessments"][2].update({"bias_level": "no_indication", "verbatim_quote": "Full recruitment criteria, missing-data handling, blinding, and calibration tables appear only in the paywalled full text not included in this local import."}),
            ),
            (
                "fabricated_verbatim_quote",
                "sentence_table_quote_grounding",
                lambda s: s["studies"][0]["quality_assessments"][0].update({"verbatim_quote": "Double-blinded randomized trial of 900 patients with 0pct attrition."}),
            ),
            (
                "isolated_mismatched_grade",
                "deterministic_grade_threshold_closure",
                lambda s: s["studies"][0].update({"overall_grade": "high"}),
            ),
            (
                "unnegated_remote_overclaim",
                "no_remote_or_novelty_overclaim_guard",
                lambda s: s.update({"executive_summary": "Verified via live remote crossref coverage confirming global novelty confirmed across all published literature."}),
            ),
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
