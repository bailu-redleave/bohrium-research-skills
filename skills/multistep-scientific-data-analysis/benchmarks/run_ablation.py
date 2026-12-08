#!/usr/bin/env python3
"""Offline same-input ablation benchmark for multistep-scientific-data-analysis (synthetic only)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import sqlite3
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import core_guardrails as cg
import pipeline_engine as pe


def run_all() -> dict:
    cases = []
    with tempfile.TemporaryDirectory() as td:
        b = pathlib.Path(td)
        inp, wrk, out = b / "in", b / "wk", b / "out"
        inp.mkdir()
        dbp = inp / "lab.sqlite"
        conn = sqlite3.connect(str(dbp))
        conn.execute("CREATE TABLE meas (grp TEXT, x1 REAL, x2 REAL, y REAL)")
        rows = [
            ("A", 1.0, 2.0, 5.0), ("A", 2.0, 1.0, 6.0), ("A", 3.0, 2.0, 9.0),
            ("A", 4.0, 3.0, 12.0), ("A", 5.0, 1.0, 12.0), ("A", 6.0, 2.0, 15.0),
            ("A", 6.0, 2.0, 15.0),  # exact duplicate
            ("B", 1.0, 1.0, 20.0), ("B", 2.0, 2.0, 22.0), ("B", 3.0, 1.0, 24.0),
            ("B", 4.0, 2.0, 26.0), ("B", 5.0, 3.0, 28.0), ("B", 6.0, 2.0, 180.0),  # extreme outlier
        ]
        conn.executemany("INSERT INTO meas VALUES (?,?,?,?)", rows)
        conn.commit()
        conn.close()
        cg.write_json_lf(inp / "case.json", {"case_id": "DA-SYN", "output_contract": {"case_id": "k", "status": "answered|partial", "result": "o", "claims": "a", "uncertainties": "o"}})

        pr = pe.build_parser()
        pe.cmd_init(pr.parse_args(["init", "--input", str(inp), "--work", str(wrk), "--output", str(out)]))

        # A1: Block mutating SQL
        bad_spec = {"case_id": "DA-SYN", "primary_source": {"type": "sqlite", "file": "lab.sqlite", "sql": "DROP TABLE meas"}}
        cg.write_json_lf(wrk / "bad_sql.json", bad_spec)
        blocked = False
        try:
            pe.cmd_run(pr.parse_args(["run", "--spec", str(wrk / "bad_sql.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out)]))
        except ValueError:
            blocked = True
        cases.append({"id": "A1_sqlite_readonly_injection_block", "blocked": blocked, "pass": blocked})

        # Full clean SQLite run for A2-A5
        spec = {
            "case_id": "DA-SYN",
            "primary_source": {"type": "sqlite", "file": "lab.sqlite", "table": "meas"},
            "cleaning_steps": [
                {"op": "drop_exact_duplicates"},
                {"op": "flag_outliers_iqr", "columns": ["y"], "k": 1.5},
            ],
            "analyses": [
                {"id": "CMP", "type": "group_compare", "group_col": "grp", "value_col": "y"},
                {"id": "COR", "type": "correlation", "x_col": "x1", "y_col": "y", "exclude_flagged_outliers": True},
            ],
        }
        cg.write_json_lf(wrk / "spec.json", spec)
        cg.write_text_lf(wrk / "tpl.md", "Raw={{n_rows_raw}}, Clean={{n_rows_clean}}, p={{CMP.p_primary}}, bad={{MISSING_KEY}}.")
        pe.cmd_run(pr.parse_args(["run", "--spec", str(wrk / "spec.json"), "--report-template", str(wrk / "tpl.md"), "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(wrk), "--output", str(out)]))
        res = cg.read_json_strict(out / "result.json")
        val = cg.read_json_strict(out / "validation.json")
        led = res["result"]["cleaning_ledger"]
        cases.append({"id": "A2_non_silent_cleaning_ledger", "raw": led[0]["rows_after"], "after_dedup": led[1]["rows_after"], "flagged_out": led[2]["rows_affected"], "pass": led[0]["rows_after"] == 13 and led[1]["rows_after"] == 12 and led[2]["rows_affected"] == 1})
        cmp_a = res["result"]["analyses"][0]
        cases.append({"id": "A3_assumption_and_outlier_sensitivity", "rec": cmp_a["recommended_test"], "has_sens": "sensitivity_without_outliers_p" in cmp_a, "pass": cmp_a["recommended_test"] == "mann_whitney_u" and "sensitivity_without_outliers_p" in cmp_a})
        # A4: Exact multiple OLS y = 1 + 2*x1 + 3*x2
        ols = pe._fit_ols([[1, 0], [0, 1], [2, 1], [3, 2], [1, 3]], [3.0, 4.0, 8.0, 13.0, 12.0], ["x1", "x2"])
        holm = pe._holm_bonferroni([("t1", 0.01), ("t2", 0.04), ("t3", 0.03)])
        cases.append({"id": "A4_ols_exact_and_holm", "r2": ols["r2"], "holm": holm, "pass": ols["r2"] == 1.0 and abs(ols["coefficients"]["x1"] - 2.0) < 1e-5 and abs(holm["t1"] - 0.03) < 1e-9 and holm["t2"] >= 0.04})
        # A5: Report backfill + unresolved placeholder detection
        ans_m = res["result"]["answer_markdown"]
        cases.append({"id": "A5_report_backfill_and_key_guard", "backfilled": "Raw=13, Clean=12" in ans_m, "caught_bad_key": val["scorecard"]["unresolved_backfill_keys"] == 1, "pass": "Raw=13, Clean=12" in ans_m and val["scorecard"]["unresolved_backfill_keys"] == 1})

    passed = sum(1 for c in cases if c["pass"])
    print(f"=== OFFLINE ABLATION (SYNTHETIC, NON-OFFICIAL): {passed}/{len(cases)} PASS ===")
    for c in cases:
        print(f"  [{'PASS' if c['pass'] else 'FAIL'}] {c['id']}: {json.dumps({k: v for k, v in c.items() if k not in ('id', 'pass')}, ensure_ascii=False)}")
    if passed != len(cases):
        raise SystemExit(1)
    return {"passed": passed, "total": len(cases)}


if __name__ == "__main__":
    run_all()
