#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for scientific-sql-analyst (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "sql_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "sql-spec-template.json"


def _run_probe(name: str, mutator, expected_check: str, mutate_input: bool = False) -> bool:
    with tempfile.TemporaryDirectory() as td:
        td_p = pathlib.Path(td)
        inp, work, out = td_p / "inp", td_p / "work", td_p / "out"
        shutil.copytree(DEMO, inp)
        subprocess.run([
            sys.executable, str(ENGINE), "init",
            "--case", str(inp / "sample-case.json"),
            "--input", str(inp), "--work", str(work), "--output", str(out),
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if mutate_input:
            p = inp / "samples.csv"
            p.write_text(p.read_text(encoding="utf-8") + "S99,Z,1\n", encoding="utf-8")
        spec = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        mutator(spec)
        sp = work / "mutated.json"
        sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        subprocess.run([
            sys.executable, str(ENGINE), "build",
            "--spec", str(sp), "--case", str(inp / "sample-case.json"),
            "--input", str(inp), "--index", str(work / "material-index.json"),
            "--work", str(work), "--output", str(out),
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = val["checks"].get(expected_check) == "WARN"
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {expected_check}={val['checks'].get(expected_check)}")
        return ok


def main() -> int:
    probes = [
        ("P1_destructive_delete_sql", lambda s: s["queries"][0].update({"sql": "DELETE FROM samples WHERE status_code = 9;"}), "readonly_sql_only", False),
        ("P2_coded_column_avg", lambda s: s["queries"][0].update({"sql": "SELECT AVG(status_code) AS bad_avg FROM samples;", "verified_metrics": []}), "coded_categorical_agg_guard", False),
        ("P3_naive_1tomany_inflation", lambda s: s["queries"][1].update({"sql": "SELECT s.sample_id, m.strength_mpa FROM samples s JOIN measurements m ON s.sample_id = m.sample_id;", "base_tables": ["samples"], "verified_metrics": []}), "join_inflation_guard", False),
        ("P4_metric_drift", lambda s: s["queries"][1]["verified_metrics"][0].update({"expected_value": 99.9}), "claimed_vs_actual_metrics", False),
        ("P5_broken_sql_column", lambda s: s["queries"][0].update({"sql": "SELECT nonexistent_col FROM samples;", "verified_metrics": []}), "live_sql_execution_zero_errors", False),
        ("P6_input_mutated", lambda s: None, "input_immutability_verified", True),
    ]
    res = [_run_probe(n, fn, ck, mi) for n, fn, ck, mi in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
