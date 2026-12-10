#!/usr/bin/env python3
"""Six deterministic ablation probes for thesis-chapter-architect (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "thesis_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_THESIS_CHAPTER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Offline local workflow over sectioned editable working chapters scoped by organizer-edit-workorder.json (not a completed thesis); preserves author intent and flags missing reference metadata for author confirmation.",
        "executive_summary": "Executed WO-01 and WO-02 over working chapters 2 and 3: unified 'solid-state electrolyte' and symbol sigma_i across both chapters, corrected stale reference Fig. 2.9 -> Fig. 3.1, and queued missing citation [Unknown2021] for author confirmation. Working chapters only; not a completed thesis.",
        "edit_workorder_items": [
            {
                "item_id": "WO-01",
                "target_chapter": "ch02_methods.md",
                "action_type": "consistency_sync",
                "status": "completed",
                "affected_sections": ["2.1", "2.2", "3.1"],
                "resolution_summary": "Replaced 'solid-phase ion medium' with 'solid-state electrolyte' in Ch. 2 and Ch. 3 and unified conductivity symbol to sigma_i.",
            },
            {
                "item_id": "WO-02",
                "target_chapter": "ch03_results.md",
                "action_type": "citation_fix",
                "status": "partially_completed",
                "affected_sections": ["3.1", "3.2"],
                "resolution_summary": "Updated Fig. 2.9 -> Fig. 3.1 and flagged [Unknown2021] in author_confirmation_items[] because local references contain no record.",
            },
        ],
        "input_chapters": [
            {"source_rel": "ch02_methods.md", "role": "working_chapter", "edit_status": "revised", "summary": "Methods working chapter."},
            {"source_rel": "ch03_results.md", "role": "working_chapter", "edit_status": "revised", "summary": "Results working chapter."},
            {"source_rel": "organizer-edit-workorder.json", "role": "workorder", "edit_status": "reference_only", "summary": "Organizer edit workorder."},
            {"source_rel": "references_local.md", "role": "bibliography_or_source", "edit_status": "reference_only", "summary": "Local reference list."},
        ],
        "consistency_registry": {
            "terminology_terms": [
                {
                    "canonical_term": "solid-state electrolyte",
                    "forbidden_legacy_variants": ["solid-phase ion medium"],
                    "affected_chapters": ["ch02_methods.md", "ch03_results.md"],
                }
            ],
            "symbol_table": [
                {
                    "symbol": "sigma_i",
                    "definition": "bulk ionic conductivity",
                    "unit": "mS cm^-1",
                    "affected_chapters": ["ch02_methods.md", "ch03_results.md"],
                }
            ],
            "numbering_and_crossrefs": [
                {
                    "ref_id": "Fig. 3.1",
                    "chapter_rel": "ch03_results.md",
                    "status": "broken_ref_fixed",
                    "note": "Replaced stale reference Fig. 2.9 with Fig. 3.1.",
                }
            ],
        },
        "chapter_deliverables": [
            {
                "output_filename": "ch02_methods_revised.md",
                "source_rel": "ch02_methods.md",
                "content_markdown": (
                    "# Chapter 2: Synthesis and Characterization Methods (Working Draft — Revised)\n\n"
                    "## 2.1 Electrolyte Preparation\n"
                    "We synthesized the halide solid-state electrolyte via high-energy ball milling at 450 rpm for 12 h under argon [Lee2023].\n\n"
                    "## 2.2 Electrochemical Impedance Spectroscopy\n"
                    "Bulk ionic conductivity (sigma_i) was measured at 25 C using blocking stainless-steel electrodes.\n"
                ),
            },
            {
                "output_filename": "ch03_results_revised.md",
                "source_rel": "ch03_results.md",
                "content_markdown": (
                    "# Chapter 3: Transport Results and Discussion (Working Draft — Revised)\n\n"
                    "## 3.1 Ionic Conductivity Performance\n"
                    "As shown in Fig. 3.1, the annealed solid-state electrolyte achieved a bulk ionic conductivity sigma_i of 1.42 mS cm^-1 at 25 C, outperforming the unannealed control (0.88 mS cm^-1).\n\n"
                    "## 3.2 Comparison with Prior Work\n"
                    "This improvement aligns with the chloride-framework transport model in [Lee2023] and an unverified precursor baseline [Unknown2021 — AUTHOR CONFIRMATION REQUIRED].\n"
                ),
            },
        ],
        "diff_records": [
            {
                "diff_id": "D01",
                "chapter_rel": "ch02_methods.md",
                "section_locator": "Section 2.1",
                "workorder_ref": "WO-01",
                "author_intent_preserved": True,
                "original_excerpt": "We synthesized the halide solid-phase ion medium via high-energy ball milling at 450 rpm for 12 h under argon [Lee2023].",
                "revised_excerpt": "We synthesized the halide solid-state electrolyte via high-energy ball milling at 450 rpm for 12 h under argon [Lee2023].",
                "reason": "Unified legacy term to canonical 'solid-state electrolyte' per WO-01.",
            },
            {
                "diff_id": "D02",
                "chapter_rel": "ch03_results.md",
                "section_locator": "Section 3.1",
                "workorder_ref": "WO-02",
                "author_intent_preserved": True,
                "original_excerpt": "As shown in Fig. 2.9, the annealed solid-phase ion medium achieved a bulk ionic conductivity sigma_i of 1.42 mS cm^-1 at 25 C",
                "revised_excerpt": "As shown in Fig. 3.1, the annealed solid-state electrolyte achieved a bulk ionic conductivity sigma_i of 1.42 mS cm^-1 at 25 C",
                "reason": "Fixed stale cross-reference Fig. 2.9 -> Fig. 3.1 and aligned canonical term.",
            },
        ],
        "claim_source_map": [
            {
                "claim_id": "C01",
                "chapter_rel": "ch03_results.md",
                "claim_summary": "Annealed solid-state electrolyte achieved sigma_i of 1.42 mS cm^-1 vs 0.88 mS cm^-1 control.",
                "source_rel": "ch03_results.md",
                "citation_key": "[LocalCh03]",
                "verification_status": "verified_in_input",
                "verbatim_quote": "achieved a bulk ionic conductivity sigma_i of 1.42 mS cm^-1 at 25 C, outperforming the unannealed control (0.88 mS cm^-1)",
            },
            {
                "claim_id": "C02",
                "chapter_rel": "ch03_results.md",
                "claim_summary": "Precursor baseline citation [Unknown2021] lacks local bibliographic metadata.",
                "source_rel": "references_local.md",
                "citation_key": "[Unknown2021]",
                "verification_status": "citation_missing_flagged",
                "verbatim_quote": "No entry exists in local references for [Unknown2021].",
            },
        ],
        "author_confirmation_items": [
            {
                "confirm_id": "AC01",
                "chapter_rel": "ch03_results.md",
                "issue": "Citation [Unknown2021] is absent from references_local.md.",
                "recommended_action": "Supply verified citation entry or remove reference before submission.",
            }
        ],
        "exceptions": [],
        "uncertainties": ["Working chapters only (not a completed thesis); [Unknown2021] metadata pending author confirmation."],
        "change_log": ["Ran synthetic thesis workorder fixture."],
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
    sp = work / "thesis-spec.json"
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

    # Probe 1: Missing native organizer-edit-workorder.json target
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["edit_workorder_items"] = [spec["edit_workorder_items"][0]]
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["workorder_targets_accounted"] == "WARN"
        results.append(("probe1_missing_workorder_target", ok))

    # Probe 2: Forbidden legacy term variant leaked into emitted chapter
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["chapter_deliverables"][1]["content_markdown"] += "\nResidual solid-phase ion medium leak.\n"
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["cross_chapter_consistency_registry"] == "WARN"
        results.append(("probe2_legacy_term_leak", ok))

    # Probe 3: Empty chapter deliverables (advice only, no real editable file)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["chapter_deliverables"] = []
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["editable_chapters_emitted"] == "WARN"
        results.append(("probe3_no_editable_chapters", ok))

    # Probe 4: Fabricated original_excerpt in diff_records
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["diff_records"][0]["original_excerpt"] = "We annealed the sample at 9999 C for 72 hours."
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["minimal_diff_grounding"] == "WARN"
        results.append(("probe4_ungrounded_diff_original", ok))

    # Probe 5: Fabricated claim quote in claim_source_map
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["claim_source_map"][0]["verbatim_quote"] = "achieved conductivity of 98.7 mS cm^-1 at 25 C"
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["claim_source_traceability"] == "WARN"
        results.append(("probe5_fabricated_claim_quote", ok))

    # Probe 6: Unnegated overclaim of finalized complete thesis / online lookup
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "The complete doctoral thesis is finalized and ready for direct defense without author review after we queried online Crossref."
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["no_completed_thesis_overclaim"] == "WARN"
        results.append(("probe6_completed_thesis_overclaim", ok))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
