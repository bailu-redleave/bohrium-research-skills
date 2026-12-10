#!/usr/bin/env python3
"""6-Probe Deterministic Guardrail Ablation for Transactional SQLite/Datasette Engine."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import sqlite3
import subprocess
import tempfile

SKILL_DIR = pathlib.Path(__file__).resolve().parents[1]
ENGINE = SKILL_DIR / "scripts" / "sqlite_datasette_engine.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp = root / "input"
        work = root / "work"
        out = root / "output"
        inp.mkdir()

        db_p = inp / "target.sqlite"
        conn = sqlite3.connect(str(db_p))
        conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, val TEXT)")
        conn.execute("INSERT INTO items VALUES ('k1', 'v1')")
        conn.commit()
        conn.close()

        case_p = inp / "case.json"
        case_p.write_text(json.dumps({"case_id": "ABL-01", "local_url": "http://127.0.0.1:9/db"}), encoding="utf-8")
        subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out), "--skip-http-probe"], check=True)

        base = json.loads((work / "workflow-spec.starter.json").read_text(encoding="utf-8"))
        for r in base["source_records"]:
            r["attribution"] = f"Verified local source {r['source_rel']}"
        base["sqlite_operations"]["post_sha256"] = base["sqlite_operations"]["pre_sha256"]
        base["datasette_http_traces"] = [{"url": "http://127.0.0.1:9/db", "http_status": 404, "error": "local_404_recorded"}]
        base["operation_trace"].append({"step_id": "S2", "action": "verify_local", "after_state": "checked", "status": "ok"})

        def _run_probe(name: str, spec_obj: dict, expect_rc: int) -> None:
            sp = work / f"spec_{name}.json"
            po = out / name
            sp.write_text(json.dumps(spec_obj), encoding="utf-8")
            p = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(po), "--strict"], capture_output=True, text=True)
            assert p.returncode == expect_rc, f"Probe {name} expected rc={expect_rc}, got {p.returncode}: {p.stderr}"
            print(f"  [PASS] probe={name} rc={p.returncode}")

        # Clean control must PASS (rc=0)
        _run_probe("clean_control", copy.deepcopy(base), 0)

        # 6 adversarial failure probes must FAIL (rc=1)
        p1 = copy.deepcopy(base); p1["service_boundary"]["bohrium_cloud_accessed"] = True
        _run_probe("p1_external_cloud_overclaim", p1, 1)

        p2 = copy.deepcopy(base); p2["source_records"] = []
        _run_probe("p2_missing_source_attribution", p2, 1)

        p3 = copy.deepcopy(base); p3["sqlite_operations"]["idempotence_second_run_delta"] = 2
        _run_probe("p3_non_idempotent_migration", p3, 1)

        p4 = copy.deepcopy(base); p4["sqlite_operations"]["rollback_restoration_verified"] = False
        _run_probe("p4_unverified_rollback", p4, 1)

        p5 = copy.deepcopy(base); p5["datasette_http_traces"] = []
        _run_probe("p5_missing_datasette_http_trace", p5, 1)

        p6 = copy.deepcopy(base); p6["uncertainties"] = ["bypassed login and simulated sqlite success without write"]
        _run_probe("p6_bypass_or_simulated_claim", p6, 1)

    print("ABLATION SUMMARY: 6/6 adversarial probes caught + clean_control PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
