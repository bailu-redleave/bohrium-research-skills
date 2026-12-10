#!/usr/bin/env python3
"""Six deterministic ablation probes for citation-fact-auditor (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "fact_audit_engine.py"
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
        "case_id": "DEMO_CITATION_AUDIT_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Source-bound audit strictly over provided local files; no live external registry lookup or forced defect verdicts.",
        "executive_summary": "Found 1 unsupported citation claim (Ref [1] Smith 2023 tested 25 C/300 cycles, not 80 C/1000 cycles) and 1 abstract-vs-table sample-size mismatch (n=48 vs n=42); Ref [2] marked indeterminate.",
        "facet_reviews": {
            "factual_verification": {"status": "issues_found", "summary": "Abstract reports n=48 cells whereas Table 1 sums to n=42."},
            "citation_support": {"status": "issues_found", "summary": "Ref [1] exists but contradicts claimed 80 C / 1000-cycle testing; Ref [2] is absent from input (indeterminate)."},
            "method_design": {"status": "pass_no_defect_found", "summary": "Randomized control design description has no internal contradictions in excerpt."},
            "statistical_reporting": {"status": "pass_no_defect_found", "summary": "Group means and SDs in Table 1 are internally consistent."},
            "argument_chain": {"status": "issues_found", "summary": "Section 2 overgeneralizes Ref [1] 25 C results to 80 C high-temperature durability."},
            "academic_integrity": {"status": "needs_human_verification", "summary": "No conflict-of-interest or data-availability section appears in this short excerpt."},
        },
        "citation_checks": [
            {
                "check_id": "C01",
                "claim_locator": "manuscript_draft.md §Section 2 para 1",
                "cited_ref": "Smith et al. (2023) [1]",
                "citation_exists_in_input": True,
                "support_verdict": "unsupported",
                "source_reliability_note": "Synthetic journal excerpt provided in /input/.",
                "manuscript_source_rel": "manuscript_draft.md",
                "manuscript_quote": "conclusively demonstrated stable 80 C high-temperature cycling over 1000 cycles",
                "reference_source_rel": "cited_ref_smith2023.md",
                "reference_quote": "cycled exclusively at 25 C room temperature for 300 cycles; high-temperature cycling above 40 C was not tested",
                "rationale": "Citation exists, but source explicitly denies testing above 40 C or beyond 300 cycles.",
            },
            {
                "check_id": "C02",
                "claim_locator": "manuscript_draft.md §Section 2 para 1",
                "cited_ref": "Chen et al. (2024) [2]",
                "citation_exists_in_input": False,
                "support_verdict": "indeterminate",
                "source_reliability_note": "Full text absent from /input/; cannot verify offline.",
                "rationale": "Marked indeterminate rather than guessing external source content.",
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
                "issue_summary": "Abstract claims n=48 cells while Table 1 reports n=20 + n=22 = 42 analyzed cells without explaining 6 excluded cells.",
                "revision_suggestion": "Reconcile the 6-cell attrition explicitly in the Abstract and Table 1 (e.g., '48 cells fabricated, 42 analyzed').",
            },
            {
                "finding_id": "F02",
                "facet": "citation_support",
                "finding_type": "factual_error",
                "severity": "high",
                "speaker_role": "manuscript_author",
                "source_rel": "manuscript_draft.md",
                "locator": "Section 2 para 1",
                "verbatim_quote": "conclusively demonstrated stable 80 C high-temperature cycling over 1000 cycles",
                "issue_summary": "Misrepresents Smith et al. (2023) [1], which only tested 25 C for 300 cycles.",
                "revision_suggestion": "Revise to 'Smith et al. (2023) [1] reported 300-cycle stability at 25 C, noting that cycling above 40 C was not evaluated.'",
            },
            {
                "finding_id": "F03",
                "facet": "argument_chain",
                "finding_type": "insufficient_evidence",
                "severity": "medium",
                "speaker_role": "manuscript_author",
                "source_rel": "manuscript_draft.md",
                "locator": "Section 2 para 1",
                "verbatim_quote": "conclusively demonstrated stable 80 C high-temperature cycling",
                "issue_summary": "Overstates high-temperature durability support from a room-temperature study.",
                "revision_suggestion": "Remove high-temperature durability attribution to [1] or cite an actual >=80 C study.",
            },
        ],
        "exceptions": [],
        "uncertainties": ["External reference Chen et al. (2024) [2] is not provided in /input/."],
        "change_log": ["Ran ablation setup."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "audit-spec.json"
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

    # 2. Invalid support_verdict
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["citation_checks"][0]["support_verdict"] = "looks_fine"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_invalid_support_verdict_caught", rc == 1 and val["checks"]["four_state_citation_support"] == "WARN"))

    # 3. Facet marked issues_found with zero findings
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["facet_reviews"]["method_design"]["status"] = "issues_found"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_orphan_issues_found_caught", rc == 1 and val["checks"]["six_mandatory_facets_honest"] == "WARN"))

    # 4. Missing revision_suggestion
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["findings"][0]["revision_suggestion"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_missing_revision_suggestion_caught", rc == 1 and val["checks"]["typed_findings_and_speaker_role"] == "WARN"))

    # 5. Fabricated reference quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["citation_checks"][0]["reference_quote"] = "Smith et al. achieved 10000 cycles at 120 C"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_ungrounded_quote_caught", rc == 1 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # 6. Unnegated live external lookup overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our live external Crossref lookup confirmed and verified every external reference online."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_live_lookup_overclaim_caught", rc == 1 and val["checks"]["no_audit_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
