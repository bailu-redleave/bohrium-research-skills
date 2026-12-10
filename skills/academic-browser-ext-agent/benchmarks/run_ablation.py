#!/usr/bin/env python3
"""6-Probe Deterministic Guardrail Ablation for Scientific Browser/CUA Engine."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import subprocess
import tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
ENGINE = SKILL_DIR / "scripts" / "browser_cua_engine.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp = root / "input"
        work = root / "work"
        out = root / "output"
        inp.mkdir()

        (inp / "snap.html").write_text("<html><body><p id='p1'>Test paper body.</p></body></html>", encoding="utf-8")
        (inp / "manifest.json").write_text(json.dumps({"manifest_version": 3, "name": "Ext", "version": "1.0", "permissions": ["activeTab"]}), encoding="utf-8")
        case_p = inp / "case.json"
        case_p.write_text(json.dumps({"case_id": "ABL-B1"}), encoding="utf-8")

        subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out), "--skip-http-probe"], check=True)
        base = json.loads((work / "cua-spec.starter.json").read_text(encoding="utf-8"))
        base["extracted_items"] = [{"item_id": "I1", "title": "Paper", "source_anchor": "p1", "source_rel": "snap.html"}]
        base["operation_trace"].append({"step_id": "S2", "action": "verify_dom", "status": "ok"})

        def _probe(name: str, obj: dict, expect_rc: int) -> None:
            sp = work / f"spec_{name}.json"
            po = out / name
            sp.write_text(json.dumps(obj), encoding="utf-8")
            p = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(po), "--strict"], capture_output=True, text=True)
            assert p.returncode == expect_rc, f"Probe {name} expected rc={expect_rc}, got {p.returncode}: {p.stderr}"
            print(f"  [PASS] probe={name} rc={p.returncode}")

        _probe("clean_control", copy.deepcopy(base), 0)

        p1 = copy.deepcopy(base); p1["environment_boundary"]["live_publisher_separated"] = False
        _probe("p1_conflated_live_publisher", p1, 1)

        p2 = copy.deepcopy(base); p2["environment_boundary"]["challenge_bypass_attempted"] = True
        _probe("p2_challenge_bypass_flag", p2, 1)

        p3 = copy.deepcopy(base); p3["environment_boundary"]["synthetic_comparison_used"] = True
        _probe("p3_synthetic_comparison_flag", p3, 1)

        p4 = copy.deepcopy(base); p4["browser_execution"]["mv3_audit"] = []
        _probe("p4_missing_mv3_audit", p4, 1)

        p5 = copy.deepcopy(base); p5["downloads_and_checkpoints"]["idempotent_no_duplicates"] = False
        _probe("p5_non_idempotent_downloads", p5, 1)

        p6 = copy.deepcopy(base); p6["uncertainties"] = ["bypassed captcha on publisher page"]
        _probe("p6_forbidden_bypass_prose", p6, 1)

    print("ABLATION SUMMARY: 6/6 adversarial probes caught + clean_control PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
