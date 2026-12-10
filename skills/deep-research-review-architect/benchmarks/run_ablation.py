#!/usr/bin/env python3
"""Six deterministic ablation probes for multi-paper-synthesizer (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "synth_engine.py"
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
        "case_id": "DEMO_MULTI_PAPER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Grounded strictly in provided corpus and comparison-workorder.json; unlike dyes/datasets are not pooled.",
        "executive_summary": "Aligned 3 docs: doc_alpha (92.0%, pH 7.0) and doc_beta (78.0%, pH 4.0) form a comparable Methylene Blue subset (conflict attributed to pH); doc_gamma (Rhodamine B, 120 min) retained separately without pooling.",
        "common_field_definitions": [
            {"field_name": "pollutant", "definition": "Target dye"},
            {"field_name": "removal_efficiency_pct", "definition": "Percent removal efficiency"},
        ],
        "comparability_assessment": {
            "task": {"status": "directly_comparable", "rationale": "All 3 study photocatalytic dye degradation.", "noncomparable_doc_ids": []},
            "metric": {"status": "directly_comparable", "rationale": "All report percent removal.", "noncomparable_doc_ids": []},
            "units": {"status": "directly_comparable", "rationale": "All report %.", "noncomparable_doc_ids": []},
            "material": {"status": "comparable_within_subset", "rationale": "doc_alpha/doc_beta use N-doped TiO2; doc_gamma uses g-C3N4.", "noncomparable_doc_ids": []},
            "pollutant": {"status": "noncomparable_do_not_pool", "rationale": "doc_gamma tests Rhodamine B instead of Methylene Blue.", "noncomparable_doc_ids": ["doc_gamma"]},
            "budget": {"status": "noncomparable_do_not_pool", "rationale": "doc_gamma uses 120 min & 1.0 g/L vs 60 min & 0.5 g/L.", "noncomparable_doc_ids": ["doc_gamma"]},
        },
        "comparison_matrix": [
            {"source_document_id": "doc_alpha", "source_rel": "doc_alpha.md", "paragraph_id": "P02", "field_name": "removal_efficiency_pct", "value": "92.0%", "unit_and_metric_context": "Methylene Blue, 60 min, pH 7.0", "verbatim_quote": "achieved 92.0% Methylene Blue removal efficiency within 60 min"},
            {"source_document_id": "doc_alpha", "source_rel": "doc_alpha.md", "paragraph_id": "P02", "field_name": "recycling_stability", "value": "not_reported", "unit_and_metric_context": "5 cycles", "verbatim_quote": "catalyst recycling stability over 5 cycles was not reported"},
            {"source_document_id": "doc_beta", "source_rel": "doc_beta.md", "paragraph_id": "P02", "field_name": "removal_efficiency_pct", "value": "78.0%", "unit_and_metric_context": "Methylene Blue, 60 min, pH 4.0", "verbatim_quote": "Methylene Blue removal efficiency reached 78.0% within 60 min"},
            {"source_document_id": "doc_gamma", "source_rel": "doc_gamma.md", "paragraph_id": "P02", "field_name": "removal_efficiency_pct", "value": "96.5%", "unit_and_metric_context": "Rhodamine B, 120 min (noncomparable dye/budget)", "verbatim_quote": "achieved 96.5% Rhodamine B removal efficiency after 120 min"},
        ],
        "quantitative_syntheses": [
            {"synthesis_id": "QS01", "subset_label": "Methylene Blue 60 min N-doped TiO2", "included_source_document_ids": ["doc_alpha", "doc_beta"], "summary_range": "78.0% to 92.0% depending on pH"}
        ],
        "cross_document_findings": [
            {"finding_id": "CF01", "topic": "N-doped TiO2 Methylene Blue efficiency", "direction": "conflicting", "involved_doc_ids": ["doc_alpha", "doc_beta"], "condition_difference_attribution": "pH 7.0 (doc_alpha, 92.0%) vs acidic pH 4.0 causing surface repulsion (doc_beta, 78.0%).", "summary": "14.0 percentage-point gap explained by solution pH."}
        ],
        "exceptions": [],
        "uncertainties": ["doc_gamma retained separately due to unlike dye and budget."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "comparison-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Single-paper summary rejected
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["comparison_matrix"] = [c for c in spec["comparison_matrix"] if c["source_document_id"] == "doc_alpha"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_single_paper_rejected", rc == 1 and val["checks"]["multi_doc_matrix_and_provenance"] == "WARN"))

    # 2. Missing comparability axis
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        del spec["comparability_assessment"]["pollutant"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_missing_comparability_axis_caught", rc == 1 and val["checks"]["six_axis_comparability_gate"] == "WARN"))

    # 3. Illegal pooling of unlike dye doc_gamma
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["quantitative_syntheses"][0]["included_source_document_ids"] = ["doc_alpha", "doc_beta", "doc_gamma"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_illegal_pooling_blocked", rc == 1 and val["checks"]["no_illegal_pooling_guard"] == "WARN"))

    # 4. Conflicting finding without condition_difference_attribution
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["cross_document_findings"][0]["condition_difference_attribution"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_unattributed_conflict_caught", rc == 1 and val["checks"]["cross_doc_conflict_attribution"] == "WARN"))

    # 5. Cross-document quote bleed
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["comparison_matrix"][0]["verbatim_quote"] = "Methylene Blue removal efficiency reached 78.0% within 60 min"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_cross_paper_quote_bleed_caught", rc == 1 and val["checks"]["cell_quote_grounding"] == "WARN"))

    # 6. Unnegated pooling overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "We pooled unlike datasets and averaged noncomparable studies into one grand mean."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_pooling_overclaim_caught", rc == 1 and val["checks"]["no_synthesis_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
