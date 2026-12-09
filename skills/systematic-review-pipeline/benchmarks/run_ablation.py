#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for systematic-review-pipeline (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "prisma_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "prisma-spec-template.json"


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
        sp = work / "mutated.json"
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
        ("P1_bare_keyword_query", lambda s: s["search_protocol"].update({"boolean_query": "diabetes cgm hba1c"}), "structured_boolean_search_protocol"),
        ("P2_prisma_math_drift", lambda s: s["claimed_prisma_counts"].update({"included_final": 9}), "two_stage_screening_and_prisma_math"),
        ("P3_missing_quality_appraisal", lambda s: s["quality_appraisals"].pop(), "multi_dim_quality_appraisal"),
        ("P4_invalid_exclusion_clause", lambda s: s["two_stage_screening"][4].update({"exclusion_clause_id": "EC99"}), "two_stage_screening_and_prisma_math"),
        ("P5_unknown_ev_citation", lambda s: s["synthesis_claims"][0].update({"claim_text": "Claim citing [EV-99].", "cited_evidence_ids": ["EV-99"]}), "reverse_citation_traceability"),
        ("P6_live_pubmed_overclaim", lambda s: s.update({"executive_summary": "A live PubMed search executed and global literature recall achieved 100%."}), "bounded_scope_no_overclaim"),
    ]
    res = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
