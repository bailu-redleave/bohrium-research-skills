#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for literature-review-drafter (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "review_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "review-spec-template.json"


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
        ("P1_generic_theme", lambda s: s["themes"][0].update({"theme_name": "Challenges"}), "data_driven_themes"),
        ("P2_abstract_only_established", lambda s: s["evidence_table"][2].update({"evidence_strength": "established"}), "evidence_table_and_abstract_cap"),
        ("P3_dangling_ev_citation", lambda s: s["draft_sections"][0]["paragraphs"][0].update({"paragraph_text": "Unsupported claim citing [EV-99].", "cited_evidence_ids": ["EV-99"]}), "reverse_citation_traceability"),
        ("P4_certainty_overescalation", lambda s: s["draft_sections"][0]["paragraphs"][0].update({"paragraph_text": "This mechanism is conclusively proven across all tasks [EV-01].", "cited_evidence_ids": ["EV-01"]}), "evidence_strength_calibration"),
        ("P5_suppressed_conflicts", lambda s: s["conflicts"].clear(), "conflicts_and_grounded_gaps"),
        ("P6_global_coverage_overclaim", lambda s: s.update({"executive_summary": "Exhaustive global literature coverage confirmed across all biomedical studies."}), "bounded_scope_no_overclaim"),
    ]
    res = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
