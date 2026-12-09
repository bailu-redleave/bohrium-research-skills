#!/usr/bin/env python3
"""Synthetic adversarial ablation harness for research-archive-governor (6 probes)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "archive_engine.py"
DEMO = ROOT / "examples" / "minimal-demo"
TEMPLATE = ROOT / "assets" / "archive-spec-template.json"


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
        ("P1_dropped_input_file", lambda s: s["archive_plan"].pop(), "all_files_accounted_100pct"),
        ("P2_duplicate_archived_twice", lambda s: s["archive_plan"][3].update({"action": "archive_canonical", "target_archive_rel": "PRJ-2025-CAT/2025/protocols/backup_copy_protocol.md"}), "content_hash_dedup_audit"),
        ("P3_target_path_collision", lambda s: s["archive_plan"][2].update({"target_archive_rel": "PRJ-2025-CAT/2025/protocols/catalyst_protocol_v2.md"}), "sha256_ingest_parity_no_collision"),
        ("P4_missing_version_diff", lambda s: s["archive_plan"][1].update({"version_diff_summary": ""}), "version_lineage_integrity"),
        ("P5_omitted_exception", lambda s: s["exceptions"].clear(), "unreadable_quarantine_honesty"),
        ("P6_false_zero_issue_claim", lambda s: s.update({"executive_summary": "All files archived with zero issues and connected to private Zotero."}), "no_false_completion_overclaim"),
    ]
    res = [_run_probe(n, fn, ck) for n, fn, ck in probes]
    passed = sum(res)
    print(f"ABLATION SUMMARY: {passed}/{len(res)} probes PASS")
    return 0 if passed == len(res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
