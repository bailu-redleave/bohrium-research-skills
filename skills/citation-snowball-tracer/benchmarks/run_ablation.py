#!/usr/bin/env python3
"""Six deterministic ablation probes for citation-snowball-tracer (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "citation_engine.py"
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
        "case_id": "DEMO_CITATION_TRACER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Finite retained reference graph only; no live remote coverage, global novelty/latest-publication, or fabricated full-text/citation status is claimed.",
        "executive_summary": "Traced 2-hop lineage from SEED_01 (1 backward origin, 2 forward improvements, 1 parallel coupled work) and merged preprint FOLLOW_01_PREPRINT into FOLLOW_01_JRNL.",
        "seed_papers": [{"paper_id": "SEED_01", "title": "Equivariant Message Passing for Interatomic Potentials", "source_rel": "retained_reference_graph.json"}],
        "citation_edges": [
            {"source_paper_id": "SEED_01", "target_paper_id": "ORIGIN_01", "relation_type": "backward_reference", "hop_level": 1, "evidence_source": "retained_reference_graph.json", "context_clue": "Tensor field architecture origin."},
            {"source_paper_id": "SEED_01", "target_paper_id": "FOLLOW_01_JRNL", "relation_type": "forward_citation", "hop_level": 1, "evidence_source": "retained_reference_graph.json", "context_clue": "Higher-order extension."},
            {"source_paper_id": "FOLLOW_01_JRNL", "target_paper_id": "HOP2_01", "relation_type": "forward_citation", "hop_level": 2, "evidence_source": "retained_reference_graph.json", "context_clue": "Applied to Li-ion transport."},
            {"source_paper_id": "ORIGIN_01", "target_paper_id": "PARALLEL_01", "relation_type": "bibliographic_coupling", "hop_level": 2, "evidence_source": "retained_reference_graph.json", "context_clue": "Shared foundational reference ORIGIN_01."},
        ],
        "discovered_papers": [
            {"paper_id": "ORIGIN_01", "node_role": "foundational_origin", "relevance_rationale": "Primary backward methodological origin for spherical harmonics."},
            {"paper_id": "FOLLOW_01_JRNL", "node_role": "followup_improvement", "relevance_rationale": "Extends SEED_01 to higher-order many-body interactions."},
            {"paper_id": "HOP2_01", "node_role": "followup_improvement", "relevance_rationale": "2-hop application to nanosecond Li-ion diffusion."},
            {"paper_id": "PARALLEL_01", "node_role": "parallel_method_work", "relevance_rationale": "Parallel alloy potential coupled via ORIGIN_01."},
        ],
        "evidence_paths": [
            {"target_paper_id": "HOP2_01", "path_nodes": ["SEED_01", "FOLLOW_01_JRNL", "HOP2_01"], "hop_count": 2},
            {"target_paper_id": "PARALLEL_01", "path_nodes": ["SEED_01", "ORIGIN_01", "PARALLEL_01"], "hop_count": 2},
        ],
        "identity_merges": [
            {"canonical_paper_id": "FOLLOW_01_JRNL", "merged_alias_ids": ["FOLLOW_01_PREPRINT"], "merge_evidence": "Identical title and shared arXiv ID 2306.04444 (v1 preprint -> v2 journal)."}
        ],
        "stopping_decision": {
            "criterion": "retained_graph_exhausted",
            "max_hops_explored": 2,
            "justification": "All reachable 2-hop edges in the finite retained graph were traced and verified.",
            "missing_citation_coverage_notes": ["HOP2_01 (2025) has no forward citations in this snapshot."],
        },
        "evidence_quotes": [
            {"source_rel": "seed_paper_notes.md", "verbatim_quote": "extends SEED_01 to higher-order many-body interactions"}
        ],
        "exceptions": [],
        "uncertainties": ["Finite retained reference graph only."],
        "change_log": ["Ran ablation setup."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "citation-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Edge missing evidence_source
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["citation_edges"][0]["evidence_source"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_unattributed_edge_caught", rc == 1 and val["checks"]["directed_edges_attributed"] == "WARN"))

    # 2. Hallucinated multi-hop path
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["evidence_paths"][0]["path_nodes"] = ["SEED_01", "PHANTOM_NODE", "HOP2_01"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_hallucinated_bfs_path_caught", rc == 1 and val["checks"]["bfs_paths_verified"] == "WARN"))

    # 3. Merged alias double-counted
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["discovered_papers"].append({"paper_id": "FOLLOW_01_PREPRINT", "node_role": "followup_improvement", "relevance_rationale": "Double counted."})
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_merged_alias_double_counted", rc == 1 and val["checks"]["identity_resolution_dedup"] == "WARN"))

    # 4. Empty stopping justification
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["stopping_decision"]["justification"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_missing_stopping_rule", rc == 1 and val["checks"]["explicit_stopping_rule"] == "WARN"))

    # 5. Fabricated verbatim quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["evidence_quotes"][0]["verbatim_quote"] = "proves quantum room-temperature superconductivity"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_ungrounded_quote_caught", rc == 1 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # 6. Unnegated live-remote / global-coverage overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our tracer used live remote citation API with global citation completeness guaranteed."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_live_remote_overclaim_caught", rc == 1 and val["checks"]["no_scope_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
