#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for paper-claim-data-extractor (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "extract_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "extract-spec-template.json"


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
        ("P1_dropped_field_id", lambda s: s["extracted_fields"].pop(), "target_fields_100pct_coverage"),
        ("P2_absent_filled_zero", lambda s: s["extracted_fields"][3].update({"scalar": 0}), "absent_field_not_zero_guard"),
        ("P3_missing_condition", lambda s: s["extracted_fields"][0].update({"experimental_condition": ""}), "condition_context_binding"),
        ("P4_scalar_number_drift", lambda s: s["extracted_fields"][0].update({"scalar": "2.70"}), "scalar_numeric_fidelity"),
        ("P5_speculative_as_conclusion", lambda s: s["extracted_fields"][1].update({"claim_type": "explicit_conclusion"}), "epistemic_claim_type_calibration"),
        ("P6_conflict_missing_detail", lambda s: s["extracted_fields"][2].update({"conflict_detail": ""}), "source_conflict_disclosure"),
    ]
    res = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
