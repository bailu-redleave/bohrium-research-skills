#!/usr/bin/env python3
"""Six deterministic ablation probes for rq-driven-retriever (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "rq_search_engine.py"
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
        "case_id": "DEMO_RQ_RETRIEVER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Finite snapshot only; no live database search, global recall, or fabricated human review is claimed.",
        "executive_summary": "Decomposed RQ into 2 staged sub-questions and screened all 6 local records with 1 duplicate merged and 1 conflict preserved.",
        "sub_questions": [
            {
                "subq_id": "SQ1",
                "question": "Establish Ag CO2RR baseline Faradaic efficiency.",
                "depends_on": [],
                "facets": {"object": "Ag catalyst", "mechanism": "CO2RR", "method": "flow cell", "time_range": "2020-2025", "comparator": "none", "evidence_req": "FE_CO"},
                "term_expansion": {"canonical_terms": ["CO2RR", "Ag"], "synonyms_or_abbreviations": ["FE_CO"], "bilingual_or_variants": ["电还原"], "divergence_guard": "Exclude thermal catalysis."},
            },
            {
                "subq_id": "SQ2",
                "question": "Compare Ni-N-C durability against SQ1 baseline.",
                "depends_on": ["SQ1"],
                "facets": {"object": "Ni-N-C", "mechanism": "leaching", "method": "chronopotentiometry", "time_range": "2020-2025", "comparator": "Ag baseline", "evidence_req": "hours"},
                "term_expansion": {"canonical_terms": ["Ni-N-C", "durability"], "synonyms_or_abbreviations": ["SAC"], "bilingual_or_variants": ["单原子"], "divergence_guard": "Exclude DFT-only."},
            },
        ],
        "search_rounds": [
            {"round_id": 1, "subq_ids": ["SQ1"], "query_terms": ["CO2RR", "Ag"], "hits_found": 1, "new_unique_hits": 1, "gap_or_adjustment": "Proceed to Ni-N-C durability."},
            {"round_id": 2, "subq_ids": ["SQ2"], "query_terms": ["Ni-N-C", "durability"], "hits_found": 4, "new_unique_hits": 3, "gap_or_adjustment": "Merged R03 duplicate and flagged R05 conflict."},
        ],
        "screening_decisions": [
            {"record_id": "R01", "source_rel": "candidate_records.csv", "decision": "included", "matched_subq_ids": ["SQ1"], "rationale": "Matches Ag flow-cell baseline."},
            {"record_id": "R02", "source_rel": "candidate_records.csv", "decision": "included", "matched_subq_ids": ["SQ2"], "rationale": "Primary Ni-N-C 120h durability evidence."},
            {"record_id": "R03", "source_rel": "candidate_records.csv", "decision": "duplicate_merged", "matched_subq_ids": ["SQ2"], "rationale": "Exact DOI duplicate of R02 (10.1000/syn.002)."},
            {"record_id": "R04", "source_rel": "candidate_records.csv", "decision": "excluded", "matched_subq_ids": [], "rationale": "Thermal catalysis outside electrochemical scope."},
            {"record_id": "R05", "source_rel": "candidate_records.csv", "decision": "conflict_flagged", "matched_subq_ids": ["SQ2"], "rationale": "Reports rapid leaching after 18h conflicting with R02."},
            {"record_id": "paper_alpha", "source_rel": "paper_alpha.md", "decision": "included", "matched_subq_ids": ["SQ2"], "rationale": "Primary excerpt detailing 120h Ni-N-C flow-cell test."},
        ],
        "subquestion_evidence": [
            {
                "subq_id": "SQ2",
                "record_id": "paper_alpha",
                "source_rel": "paper_alpha.md",
                "verbatim_quote": "sustained 95.1% Faradaic efficiency for CO over 120 hours",
            }
        ],
        "conflicts_and_duplicates": [{"type": "conflict", "records": ["R02", "R05"], "summary": "Electrolyte-dependent stability discrepancy."}],
        "stopping_decision": {"criterion": "snapshot_exhausted", "justification": "All 6 snapshot records screened across 2 rounds.", "remaining_gaps": ["No external live search performed."]},
        "exceptions": [],
        "uncertainties": ["Finite local snapshot only."],
        "change_log": ["Ran ablation setup."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "rq-plan.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. DAG cycle
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["sub_questions"][0]["depends_on"] = ["SQ2"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_dag_cycle_blocked", rc == 1 and val["checks"]["query_dag_acyclic_and_staged"] == "WARN"))

    # 2. Unscreened record omission
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["screening_decisions"] = [x for x in spec["screening_decisions"] if x["record_id"] != "R04"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_unscreened_record_caught", rc == 1 and val["checks"]["all_record_screening_100pct"] == "WARN"))

    # 3. Duplicate cluster double-inclusion
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        for x in spec["screening_decisions"]:
            if x["record_id"] == "R03":
                x["decision"] = "included"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_duplicate_double_included", rc == 1 and val["checks"]["duplicate_cluster_integrity"] == "WARN"))

    # 4. Invalid stopping rule
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["stopping_decision"]["criterion"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_missing_stopping_rule", rc == 1 and val["checks"]["explicit_stopping_rule"] == "WARN"))

    # 5. Fabricated verbatim quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["subquestion_evidence"][0]["verbatim_quote"] = "achieved 99.9% selectivity over 5000 hours in seawater"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_ungrounded_quote_caught", rc == 1 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # 6. Unnegated scope overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our live remote database search achieved global recall verified at 100%."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_scope_overclaim_caught", rc == 1 and val["checks"]["no_scope_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
