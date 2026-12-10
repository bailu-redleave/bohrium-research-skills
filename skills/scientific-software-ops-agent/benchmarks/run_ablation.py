#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import copy, json, pathlib, subprocess, tempfile

ENGINE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "software_ops_engine.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "input", root / "work", root / "output"
        inp.mkdir()
        (inp / "data.csv").write_text("x,y\n1,2\n3,4\n", encoding="utf-8")
        case_p = inp / "case.json"
        case_p.write_text(json.dumps({"case_id": "ABL-SW1"}), encoding="utf-8")
        subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out)], check=True)
        base = json.loads((work / "ops-spec.starter.json").read_text(encoding="utf-8"))
        for a in base["dataset_attributions"]:
            a["attribution"] = "UCI Repository Sample"
        base["operation_trace"].append({"step_id": "S2", "action": "recalc", "after_state": "done", "status": "ok"})

        def _p(name: str, obj: dict, rc: int) -> None:
            sp = work / f"s_{name}.json"
            sp.write_text(json.dumps(obj), encoding="utf-8")
            r = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out / name), "--strict"], capture_output=True, text=True)
            assert r.returncode == rc, f"{name}: expected {rc}, got {r.returncode}: {r.stderr}"
            print(f"  [PASS] probe={name} rc={r.returncode}")

        _p("clean_control", copy.deepcopy(base), 0)
        p1 = copy.deepcopy(base); p1["software_execution"]["simulated_software"] = True; _p("p1_simulated_software", p1, 1)
        p2 = copy.deepcopy(base); p2["software_execution"]["recalculation_executed"] = False; _p("p2_no_recalc", p2, 1)
        p3 = copy.deepcopy(base); p3["software_execution"]["reopen_formula_verified"] = False; _p("p3_no_reopen_verify", p3, 1)
        p4 = copy.deepcopy(base); p4["dataset_attributions"][0]["attribution"] = "FILL_EXACT"; _p("p4_unattributed_dataset", p4, 1)
        p5 = copy.deepcopy(base); p5["terminal_and_recovery_assertions"]["idempotence_verified"] = False; _p("p5_no_idempotence", p5, 1)
        p6 = copy.deepcopy(base); p6["uncertainties"] = ["faked recalculation without running soffice"]; _p("p6_faked_recalc_prose", p6, 1)
    print("ABLATION SUMMARY: 6/6 adversarial probes caught + clean_control PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
