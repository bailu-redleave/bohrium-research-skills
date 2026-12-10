#!/usr/bin/env python3
"""Six deterministic ablation probes for paper-from-materials-architect (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "paper_writer_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_PAPER_FROM_MATERIALS_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Drafted strictly from experiment_results.csv and references_local.md; missing Figure 1 asset flagged explicitly; no causal proof beyond bench observation.",
        "executive_summary": "Drafted editable 9-section manuscript reporting treated_catalyst_b yield 86.2 +/- 1.9% vs control 71.4 +/- 2.8% (n=12 per group, p = 0.004) with verbatim numeric alignment and [MISSING_MATERIAL_FLAG] for absent Figure 1.",
        "manuscript_title": "Yield Comparison of Treated Catalyst B Under Mild Heating Conditions (Synthetic Draft)",
        "material_index": [
            {"source_rel": "experiment_results.csv", "role": "experiment_data", "target_sections": ["abstract", "results"], "notes": "Group means, SDs, n=12, p=0.004."},
            {"source_rel": "references_local.md", "role": "reference_source", "target_sections": ["introduction", "methods", "references"], "notes": "Condition notes (60 C, 4 h) and [Kim2023]."},
        ],
        "manuscript_sections": {
            "abstract": "In bench runs (n=12 per group, 60 C for 4 h), treated_catalyst_b was associated with a mean yield of 86.2 +/- 1.9% compared with 71.4 +/- 2.8% for control (p = 0.004).",
            "introduction": "Porous catalyst stability under mild heating has been characterized in prior work [Kim2023]. Here we summarize bench yield outcomes from supplied materials.",
            "methods": "Reactions were conducted at 60 C for 4 h across control (n=12) and treated_catalyst_b (n=12) groups. [MISSING_MATERIAL_FLAG: full reagent lot numbers and statistical test name require author input.]",
            "results": "As recorded in experiment_results.csv, treated_catalyst_b achieved 86.2 +/- 1.9% yield versus 71.4 +/- 2.8% in control (p = 0.004; control reference p = 1.0). [MISSING_MATERIAL_FLAG: Figure 1 image asset not provided.]",
            "discussion": "The observed yield increase aligns qualitatively with mild-heating stability considerations [Kim2023], while remaining associative rather than proving a direct causal mechanism.",
            "limitations": "Only summary group statistics (n=12) and one reference [Kim2023] were supplied; raw per-run replicates and Figure 1 were unavailable.",
            "conclusions": "Within the supplied local dataset, treated_catalyst_b showed higher observed mean yield (86.2% vs 71.4%, p = 0.004) under 60 C, 4 h conditions.",
            "references": "[Kim2023] S. Kim et al. (2023), Porous catalyst stability under mild heating, Synthetic Catalysis Journal, DOI: 10.9999/syn.cat.2023.01.",
            "data_availability": "Summary metrics are contained in local /input/experiment_results.csv. [MISSING_MATERIAL_FLAG: public repository DOI to be supplied by author.]",
        },
        "figure_table_text_alignment": [
            {
                "align_id": "AL01",
                "source_rel": "experiment_results.csv",
                "source_value_verbatim": "treated_catalyst_b,12,86.2,1.9,0.004",
                "manuscript_value_verbatim": "86.2 +/- 1.9% (n=12, p = 0.004)",
                "status": "aligned",
            },
            {
                "align_id": "AL02",
                "source_rel": "experiment_results.csv",
                "source_value_verbatim": "control,12,71.4,2.8,1.0",
                "manuscript_value_verbatim": "71.4 +/- 2.8% (n=12, p=1.0)",
                "status": "aligned",
            },
        ],
        "citation_claim_map": [
            {
                "citation_key": "[Kim2023]",
                "section": "introduction",
                "claim_summary": "Porous catalyst stability under mild heating.",
                "source_rel": "references_local.md",
                "doi_or_id": "10.9999/syn.cat.2023.01",
                "verification_status": "verified_in_input",
                "verbatim_quote": "Porous catalyst stability under mild heating",
            }
        ],
        "evidence_quotes": [
            {"source_rel": "references_local.md", "verbatim_quote": "treated_catalyst_b achieved mean yield 86.2 +/- 1.9% versus control 71.4 +/- 2.8% (p = 0.004)"}
        ],
        "author_review_checklist": [
            {"item_id": "AR01", "issue": "Figure 1 image asset missing from /input/.", "action": "Attach Figure 1 and confirm caption before journal submission."}
        ],
        "exceptions": [],
        "uncertainties": ["Raw per-run replicates and Figure 1 image asset were not included in /input/."],
        "change_log": ["Ran synthetic scientific paper drafting fixture."],
        "contract_fields": {},
    }


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    return in_dir, work, out, _baseline_spec()


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "paper-spec.json"
    sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    r = _cli([
        "build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"),
        "--input", str(in_dir), "--index", str(work / "material-index.json"),
        "--work", str(work), "--output", str(out), "--strict",
    ])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # Probe 1: Missing material in material_index
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["material_index"] = [spec["material_index"][0]]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_missing_material", rc != 0 and val["checks"]["material_provenance_accounting"] == "WARN"))

    # Probe 2: Empty required section
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["manuscript_sections"]["methods"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_empty_required_section", rc != 0 and val["checks"]["manuscript_sections_complete"] == "WARN"))

    # Probe 3: Silent numeric drift between source and manuscript
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["figure_table_text_alignment"][0]["manuscript_value_verbatim"] = "90.0 +/- 1.9% (n=12, p = 0.004)"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_numeric_drift", rc != 0 and val["checks"]["tri_directional_numeric_alignment"] == "WARN"))

    # Probe 4: Fabricated citation quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["citation_claim_map"][0]["verbatim_quote"] = "Catalyst lasted 10,000 hours at 900 C"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_fabricated_citation_quote", rc != 0 and val["checks"]["citation_claim_binding"] == "WARN"))

    # Probe 5: Fabricated evidence quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["evidence_quotes"][0]["verbatim_quote"] = "mean yield was 99.5% across 100 runs"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_fabricated_evidence_quote", rc != 0 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # Probe 6: Unnegated causal overclaim & fabricated experiment
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our bench data definitively proves causation and additional unrecorded experiments confirmed it."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_causal_overclaim", rc != 0 and val["checks"]["no_causal_or_external_overclaim"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
