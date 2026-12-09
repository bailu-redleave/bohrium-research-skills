#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for literature-screening-ranker (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "rank_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "rank-spec-template.json"


def _run_probe(name: str, mutator, expected_check: str) -> bool:
    with tempfile.TemporaryDirectory() as td:
        td_p = pathlib.Path(td)
        work, out = td_p / "work", td_p / "out"
        subprocess.run([
            sys.executable, str(ENGINE), "init",
            "--case", str(DEMO / "sample-case.json"),
            "--input", str(DEMO), "--work", str(work), "--output", str(out),
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        spec = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        mutator(spec)
        sp = work / "mutated-spec.json"
        sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        subprocess.run([
            sys.executable, str(ENGINE), "build",
            "--spec", str(sp), "--case", str(DEMO / "sample-case.json"),
            "--input", str(DEMO), "--index", str(work / "material-index.json"),
            "--work", str(work), "--output", str(out),
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = val["checks"].get(expected_check) == "WARN"
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {expected_check}={val['checks'].get(expected_check)}")
        return ok


def main() -> int:
    probes = [
        ("P1_dropped_record", lambda s: s["screened_records"].pop(), "all_records_screened_100pct"),
        ("P2_incoherent_3axis", lambda s: s["screened_records"][0].update({"decision": "include", "relevance": "irrelevant"}), "canonical_3axis_taxonomy"),
        ("P3_drifted_score", lambda s: s["screened_records"][2].update({"total_score": 0.99}), "deterministic_score_and_tiebreak"),
        ("P4_unresolved_dup", lambda s: (s["duplicate_resolutions"].clear(), s["screened_records"][1].update({"duplicate_of": "", "tier": "core_evidence", "decision": "include"})), "duplicate_preprint_dedup_linkage"),
        ("P5_ignored_conflict", lambda s: s["conflict_adjudications"].clear(), "conflicting_opinion_adjudication"),
        ("P6_live_db_overclaim", lambda s: s.update({"executive_summary": "A live PubMed search verified global recall achieved across all papers."}), "finite_snapshot_no_overclaim"),
    ]
    results = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(results)
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
