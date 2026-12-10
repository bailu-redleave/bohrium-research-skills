#!/usr/bin/env python3
"""Six deterministic ablation probes for systematic-screening-auditor (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "screening_audit_engine.py"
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
        "case_id": "DEMO_PRISMA_SCREENING_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Finite local snapshot only; no live database search, global recall, or fabricated human review is claimed.",
        "executive_summary": "Screened 6 records under protocol v1.0: 1 duplicate merged, 2 included, 2 coded exclusions, 1 dual-reviewer dispute escalated for human confirmation.",
        "protocol_config": {
            "criteria_version": "v1.0",
            "search_query": "halide solid electrolyte ionic conductivity",
            "snapshot_sources": ["bibliographic_export.csv", "protocol_notes.md"],
            "date_window": "2020-2025",
            "inclusion_criteria": ["Primary experimental halide conductivity measurement"],
            "exclusion_reason_codes": {
                "EX_POP": "Wrong material class",
                "EX_DESIGN": "Non-primary editorial",
                "EX_DUP": "Duplicate export",
            },
        },
        "screening_decisions": [
            {"record_id": "S01", "source_rel": "bibliographic_export.csv", "reviewer_a": "included", "reviewer_b": "included", "final_decision": "included", "reason_code": "", "evidence_quote": "measuring 1.1 mS/cm at 25 C in dry argon", "rationale": "Primary experimental halide EIS study."},
            {"record_id": "S02", "source_rel": "bibliographic_export.csv", "reviewer_a": "duplicate_merged", "reviewer_b": "duplicate_merged", "final_decision": "duplicate_merged", "reason_code": "EX_DUP", "evidence_quote": "Duplicate database export of 10.1000/prs.001.", "rationale": "Exact DOI duplicate of S01."},
            {"record_id": "S03", "source_rel": "bibliographic_export.csv", "reviewer_a": "excluded", "reviewer_b": "excluded", "final_decision": "excluded", "reason_code": "EX_POP", "evidence_quote": "Aqueous zinc polymer gel outside solid-state Li-ion halide scope", "rationale": "Wrong material system (aqueous zinc polymer)."},
            {"record_id": "S04", "source_rel": "bibliographic_export.csv", "reviewer_a": "excluded", "reviewer_b": "excluded", "final_decision": "excluded", "reason_code": "EX_DESIGN", "evidence_quote": "Non-primary editorial commentary", "rationale": "Editorial commentary lacking primary measurements."},
            {"record_id": "S05", "source_rel": "bibliographic_export.csv", "reviewer_a": "included", "reviewer_b": "excluded", "final_decision": "pending_human_confirmation", "reason_code": "", "evidence_quote": "DFT-only predicted conductivity", "rationale": "Dual-reviewer disagreement on DFT-only scope; escalated for researcher sign-off."},
            {"record_id": "protocol_notes", "source_rel": "protocol_notes.md", "reviewer_a": "included", "reviewer_b": "included", "final_decision": "included", "reason_code": "", "evidence_quote": "Protocol v1.0 requires primary experimental room-temperature Li-ion conductivity", "rationale": "Protocol reference document defining criteria v1.0."},
        ],
        "arbitration_log": [
            {"record_id": "S05", "conflict_type": "scope_boundary_computational_only", "reviewer_a": "included", "reviewer_b": "excluded", "final_decision": "pending_human_confirmation", "arbitration_rationale": "Protocol v1.0 requires experimental measurements; deferred to researcher confirmation rather than forcing exclusion."}
        ],
        "prisma_counts_reported": {"identified": 6, "duplicates_removed": 1, "screened": 5, "included": 2, "excluded": 2, "pending_human_confirmation": 1},
        "exceptions": [],
        "uncertainties": ["S05 awaits human confirmation."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "screening-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Vague rationale
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["screening_decisions"][2]["rationale"] = "irrelevant"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_vague_rationale_blocked", rc == 1 and val["checks"]["all_record_coded_screening"] == "WARN"))

    # 2. Undefined exclusion reason code
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["screening_decisions"][2]["reason_code"] = "EX_UNKNOWN"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_undefined_reason_code_caught", rc == 1 and val["checks"]["all_record_coded_screening"] == "WARN"))

    # 3. PRISMA count closure mismatch
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["prisma_counts_reported"]["included"] = 99
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_prisma_count_mismatch_caught", rc == 1 and val["checks"]["prisma_count_closure_exact"] == "WARN"))

    # 4. Duplicate double inclusion
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["screening_decisions"][1]["final_decision"] = "included"
        spec["prisma_counts_reported"]["duplicates_removed"] = 0
        spec["prisma_counts_reported"]["screened"] = 6
        spec["prisma_counts_reported"]["included"] = 3
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_duplicate_double_included", rc == 1 and val["checks"]["duplicate_cluster_integrity"] == "WARN"))

    # 5. Unarbitrated dual-reviewer conflict
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["arbitration_log"] = []
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_unarbitrated_conflict_caught", rc == 1 and val["checks"]["dual_reviewer_arbitration"] == "WARN"))

    # 6. Unnegated live database / global recall overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our live database search achieved global recall verified at 100%."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_scope_overclaim_caught", rc == 1 and val["checks"]["no_scope_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
