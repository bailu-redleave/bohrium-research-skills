#!/usr/bin/env python3
"""Six deterministic ablation probes for academic-lit-retriever (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "lit_search_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_LIT_SEARCH_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Offline local search strictly over paper_chen_2024.md, crossref_snapshot.json, and incremental_import_state.json; no live remote coverage or global novelty is claimed.",
        "executive_summary": "Executed 2 query rounds across local documents and Crossref snapshot, deduplicating 2 unique DOIs with explicit availability status and incremental import state disclosure.",
        "query_rounds": [
            {"round_id": "R1", "strategy": "initial_recall", "query_expression": "halide solid-state electrolyte AND moisture stability", "expansion_terms": ["halide", "moisture"], "source_snapshots": ["crossref_snapshot.json", "paper_chen_2024.md"], "hits_count": 2},
            {"round_id": "R2", "strategy": "synonym_expansion", "query_expression": "(halide OR chloride) AND (hydrolysis OR humidity OR impedance)", "expansion_terms": ["chloride", "hydrolysis", "humidity"], "source_snapshots": ["crossref_snapshot.json"], "hits_count": 2},
        ],
        "local_sources": [
            {"source_rel": "crossref_snapshot.json", "source_type": "crossref_snapshot", "import_state_note": "2 metadata records", "records_count": 2},
            {"source_rel": "incremental_import_state.json", "source_type": "incremental_import_state", "import_state_note": "2 imported, 1 pending unimported", "records_count": 1},
            {"source_rel": "paper_chen_2024.md", "source_type": "scientific_document", "import_state_note": "Local full text available", "records_count": 1},
        ],
        "ranked_candidates": [
            {
                "rank": 1,
                "paper_id": "P01",
                "title": "Moisture-Resistant Halide Electrolytes via Fluorine Doping",
                "authors": "M. Chen, L. Zhao",
                "year": 2024,
                "venue": "Synthetic Energy Letters",
                "doi": "10.9999/halide.2024.01",
                "availability_status": "full_text_local",
                "merged_sources": ["paper_chen_2024.md", "crossref_snapshot.json"],
                "source_rel": "paper_chen_2024.md",
                "relevance_score": 0.96,
                "relevance_rationale": "Directly measures moisture-induced conductivity decay in halide solid electrolytes.",
                "verbatim_quote": "Fluorine doping reduced moisture-induced conductivity decay by 72% after 48 h at 30% relative humidity.",
            },
            {
                "rank": 2,
                "paper_id": "P02",
                "title": "Interfacial Impedance Kinetics in Chloride Solid Electrolytes",
                "authors": "K. Sato et al.",
                "year": 2023,
                "venue": "Journal of Solid Ionics Demo",
                "doi": "10.9999/halide.2023.09",
                "availability_status": "abstract_or_metadata_only",
                "merged_sources": ["crossref_snapshot.json"],
                "source_rel": "crossref_snapshot.json",
                "relevance_score": 0.78,
                "relevance_rationale": "Relevant chloride solid electrolyte impedance kinetics; metadata-only in local snapshot.",
                "verbatim_quote": "Interfacial Impedance Kinetics in Chloride Solid Electrolytes",
            },
        ],
        "reference_graph_links": [],
        "omissions_and_limits": ["1 record pending in incremental_import_state.json; P02 has metadata only; no live remote queries performed."],
        "exceptions": [],
        "uncertainties": ["Offline finite snapshot only; no live remote coverage or global novelty is claimed."],
        "change_log": ["Ran synthetic academic retrieval fixture."],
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
    sp = work / "lit-search-spec.json"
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
    # Probe 1: Empty query expression
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["query_rounds"][0]["query_expression"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_empty_query_expr", rc != 0 and val["checks"]["multi_round_query_provenance"] == "WARN"))

    # Probe 2: Omitted local import-state file
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["local_sources"] = [s for s in spec["local_sources"] if s["source_rel"] != "incremental_import_state.json"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_omitted_import_state", rc != 0 and val["checks"]["local_sources_and_import_state"] == "WARN"))

    # Probe 3: Duplicate DOI across ranked candidates
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["ranked_candidates"][1]["doi"] = "10.9999/halide.2024.01"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_duplicate_doi", rc != 0 and val["checks"]["dedup_and_ranked_candidates"] == "WARN"))

    # Probe 4: Non-sequential rank (1, 3)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["ranked_candidates"][1]["rank"] = 3
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_bad_rank_order", rc != 0 and val["checks"]["dedup_and_ranked_candidates"] == "WARN"))

    # Probe 5: Fabricated verbatim quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["ranked_candidates"][0]["verbatim_quote"] = "Conductivity improved 5000% at 900 C"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_fabricated_quote", rc != 0 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # Probe 6: Unnegated live remote coverage / global novelty overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "We queried live Crossref and confirmed global novelty guaranteed across all literature."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_live_remote_overclaim", rc != 0 and val["checks"]["no_live_remote_or_novelty_overclaim"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
