#!/usr/bin/env python3
"""Six deterministic ablation probes for manuscript-quality-reviewer (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "quality_review_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    spec = {
        "case_id": "DEMO_QUALITY_REVIEW_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Source-bound quality review over provided files; no forced defect verdicts.",
        "executive_summary": "Audited manuscript_full_demo.md: caught Abstract/Conclusion 35% universal overclaim vs 4% on Dataset B, statistical reporting omission of n/95% CI, and absent data/code availability; clean facets passed honestly.",
        "structural_alignment": {
            "abstract_vs_body": "Abstract claims universal 35% gain across all benchmarks, contradicting Results Section 3 (4% on Dataset B).",
            "intro_questions_vs_conclusions": "Conclusion claims universal 35% gain without acknowledging weak ternary-perovskite result.",
            "methods_vs_results": "5-fold CV is matched to Results, but sample size n and CI details are omitted.",
        },
        "facet_reviews": {
            "factual_verification": {"status": "issues_found", "summary": "Abstract universal 35% claim contradicts Dataset B 4% result."},
            "citation_support": {"status": "pass_no_defect_found", "summary": "Background reference Lee et al. (2022) is neutrally attributed."},
            "method_design": {"status": "pass_no_defect_found", "summary": "5-fold CV against linear baseline is structurally coherent."},
            "statistical_reporting": {"status": "issues_found", "summary": "Reporting gap: p < 0.01 reported without sample size n or 95% CI."},
            "argument_chain": {"status": "issues_found", "summary": "Conclusion generalizes Dataset A result to all catalysis benchmarks."},
            "academic_integrity": {"status": "issues_found", "summary": "Publishability-normative gap: data and code availability statements missing."},
        },
        "findings": [
            {
                "finding_id": "Q01",
                "facet": "factual_verification",
                "issue_class": "factual_or_citation_error",
                "severity": "high",
                "speaker_role": "manuscript_author",
                "source_rel": "manuscript_full_demo.md",
                "locator": "Abstract vs Section 3 Results",
                "verbatim_quote": "achieves a universal 35% error reduction across all benchmark datasets",
                "counter_quote": "On Dataset B (ternary perovskites), MAE dropped by only 4% with overlapping error bars.",
                "issue_summary": "Abstract claims universal 35% reduction across all benchmarks while Dataset B showed only 4%.",
                "revision_suggestion": "Revise Abstract to report both datasets explicitly ('35% on Dataset A and 4% on Dataset B').",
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
                "issue_summary": "Reports p < 0.01 without sample size n, exact test statistic, or 95% CI (reporting gap, not necessarily invalid method).",
                "revision_suggestion": "Report exact sample size n, statistical test name, effect size, and 95% CI for both Dataset A and B.",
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
                "issue_summary": "Conclusion extrapolates single-dataset performance universally despite weak Dataset B gain.",
                "revision_suggestion": "Scope conclusion strictly to binary oxides (Dataset A) and discuss limitations on ternary perovskites.",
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
                "issue_summary": "Missing data and code availability statement required by most peer-reviewed venues.",
                "revision_suggestion": "Add dedicated Data Availability and Code Availability sections prior to submission.",
            },
        ],
        "exceptions": [],
        "uncertainties": ["External reference Lee et al. (2022) full text absent from local input."],
        "change_log": ["Ran ablation setup."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "review-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Missing required facet
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        del spec["facet_reviews"]["academic_integrity"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_missing_facet_caught", rc == 1 and val["checks"]["six_mandatory_facets_honest"] == "WARN"))

    # 2. Missing structural alignment
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["structural_alignment"]["abstract_vs_body"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_missing_structural_alignment", rc == 1 and val["checks"]["structural_alignment_checked"] == "WARN"))

    # 3. Invalid issue_class
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["findings"][0]["issue_class"] = "style_nitpick"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_invalid_issue_class_caught", rc == 1 and val["checks"]["typed_findings_and_speaker_role"] == "WARN"))

    # 4. Orphan issues_found facet
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["facet_reviews"]["citation_support"]["status"] = "issues_found"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_orphan_issues_found_caught", rc == 1 and val["checks"]["six_mandatory_facets_honest"] == "WARN"))

    # 5. Fabricated dual-anchor counter_quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["findings"][0]["counter_quote"] = "Dataset B actually crashed and produced NaN values."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_ungrounded_counter_quote_caught", rc == 1 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # 6. Unnegated external-check / acceptance overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our live external plagiarism check confirmed clean text with guaranteed journal acceptance."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_review_overclaim_caught", rc == 1 and val["checks"]["no_review_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
