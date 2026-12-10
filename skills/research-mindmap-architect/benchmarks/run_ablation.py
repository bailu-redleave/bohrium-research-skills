#!/usr/bin/env python3
"""Six deterministic ablation probes for research-mindmap-architect (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "mindmap_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_MINDMAP_SYNTHETIC_01",
        "status": "answered",
        "mindmap_title": "Electrolyte Interface Degradation & Mitigation",
        "scope_boundary": "Source-grounded research mind map over review_notes.md; separates verified facts from open gaps.",
        "executive_summary": "Constructed 5-node single-root research mind map linking moisture hydrolysis degradation, ALD Al2O3 mitigation (64% reduction), and high-voltage (>4.5 V) open gap.",
        "nodes": [
            {"node_id": "ROOT", "parent_id": "", "label": "Electrolyte Interface Degradation", "epistemic_type": "summary", "source_rel": "review_notes.md", "locator": "Title", "verbatim_quote": ""},
            {"node_id": "N_DEG", "parent_id": "ROOT", "label": "Moisture >50 ppm raises impedance 3.2x", "epistemic_type": "fact", "source_rel": "review_notes.md", "locator": "Fact 1", "verbatim_quote": "Moisture exposure above 50 ppm accelerates halide hydrolysis and increases interfacial impedance by 3.2x."},
            {"node_id": "N_MIT", "parent_id": "ROOT", "label": "ALD Al2O3 cuts impedance growth 64%", "epistemic_type": "fact", "source_rel": "review_notes.md", "locator": "Fact 2", "verbatim_quote": "Atomic layer deposition (ALD) Al2O3 coating reduced interfacial impedance growth by 64% over 200 cycles."},
            {"node_id": "N_INF", "parent_id": "N_MIT", "label": "Barrier likely slows moisture ingress", "epistemic_type": "inference", "source_rel": "review_notes.md", "locator": "Synthesis", "verbatim_quote": ""},
            {"node_id": "N_GAP", "parent_id": "ROOT", "label": "Open gap: >4.5 V long-term stability", "epistemic_type": "question_or_gap", "source_rel": "review_notes.md", "locator": "Open Gap", "verbatim_quote": ""},
        ],
        "edges": [
            {"source_node": "N_MIT", "target_node": "N_DEG", "relation": "contrasts", "source_rel": "review_notes.md", "rationale": "ALD coating counteracts interfacial impedance rise.", "verbatim_quote": "reduced interfacial impedance growth by 64% over 200 cycles"}
        ],
        "exceptions": [],
        "uncertainties": ["High-voltage stability above 4.5 V remains unverified in local materials."],
        "change_log": ["Built synthetic research mind map fixture."],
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
    sp = work / "mindmap-spec.json"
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
    # Probe 1: Two roots
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["nodes"][1]["parent_id"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_double_root", rc != 0 and val["checks"]["single_root_cycle_free_hierarchy"] == "WARN"))

    # Probe 2: Orphan parent_id
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["nodes"][2]["parent_id"] = "NONEXISTENT"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_orphan_parent", rc != 0 and val["checks"]["single_root_cycle_free_hierarchy"] == "WARN"))

    # Probe 3: Dangling edge endpoint
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["edges"].append({"source_node": "N_MIT", "target_node": "PHANTOM", "relation": "supports", "source_rel": "", "rationale": "bad", "verbatim_quote": ""})
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_dangling_edge", rc != 0 and val["checks"]["typed_edge_endpoint_integrity"] == "WARN"))

    # Probe 4: Invalid epistemic_type
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["nodes"][3]["epistemic_type"] = "proven_law"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_invalid_epistemic", rc != 0 and val["checks"]["single_root_cycle_free_hierarchy"] == "WARN"))

    # Probe 5: Fabricated quote on fact node
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["nodes"][1]["verbatim_quote"] = "Moisture reduced impedance by 99.9% instantly."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_fabricated_fact_quote", rc != 0 and val["checks"]["fact_node_and_edge_grounding"] == "WARN"))

    # Probe 6: Unnegated online overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "We queried online PubMed and external literature outside input confirmed all nodes."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_external_overclaim", rc != 0 and val["checks"]["no_external_fabrication_overclaim"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
