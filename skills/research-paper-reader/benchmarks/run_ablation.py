#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for evidence-linked-paper-qa (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "qa_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "qa-spec-template.json"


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
        ("P1_dropped_question", lambda s: s["answers"].pop(), "question_coverage_100pct"),
        ("P2_invalid_paragraph_id", lambda s: s["answers"][0]["claims"][0]["evidence"][0].update({"paragraph_id": "P999"}), "paragraph_id_validity"),
        ("P3_fabricated_quote", lambda s: s["answers"][0]["claims"][1]["evidence"][0].update({"quote": "Totally invented sentence not in paper."}), "quote_grounding_5level"),
        ("P4_reported_number_drift", lambda s: s["answers"][0]["claims"][1].update({"text": "可见光照射 90 min 后，降解效率为 98.1%，纯 ZnO 为 51.2%。"}), "numeric_fidelity_reported"),
        ("P5_missing_unanswered_parts", lambda s: s["answers"][2]["unanswered_parts"].clear(), "answer_status_coherence"),
        ("P6_invalid_claim_kind", lambda s: s["answers"][0]["claims"][0].update({"kind": "guess"}), "claim_kind_enum"),
    ]
    res = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
