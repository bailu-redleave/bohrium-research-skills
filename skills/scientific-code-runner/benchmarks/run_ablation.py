#!/usr/bin/env python3
"""Six deterministic anti-silent-error ablation probes for scientific-code-runner."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "code_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ENGINE)] + args,
        capture_output=True,
        text=True,
        check=False,
    )


def _base_setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r_init = _run_cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r_init.returncode == 0, r_init.stdout + r_init.stderr
    script_p = work / "analysis.py"
    shutil.copy2(in_dir / "sample_analysis.py", script_p)
    r_run = _run_cli([
        "run", "--script", str(script_p), "--label", "main_analysis", "--repeats", "2", "--seed", "42",
        "--args", f"--input {in_dir / 'dataset.csv'} --out {out / 'summary.csv'}",
        "--work", str(work),
    ])
    assert r_run.returncode == 0, r_run.stdout + r_run.stderr
    spec = {
        "case_id": "DEMO_CODE_RUNNER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Read-only analysis on synthetic fixture; no claim that Lin approved these new cases is made.",
        "executive_summary": "Cleaned synthetic dataset read-only: overall_mean_mpa=39.3 across 5 valid rows.",
        "executed_scripts": [
            {
                "run_id": "main_analysis",
                "script_path": str(script_p),
                "purpose": "Synthetic clean + mean summary",
                "seed": 42,
                "missing_value_policy": "Exclude NA and -999.",
                "duplicate_policy": "Deduplicate exact row repeats.",
                "statistical_assumptions_checked": [],
                "verified_metrics": [{"metric": "overall_mean_mpa", "expected_value": 39.3}],
            }
        ],
        "row_accounting": [
            {"dataset": "dataset.csv", "rows_raw": 8, "rows_dropped_or_dedup": 3, "rows_analyzed": 5}
        ],
        "exceptions": [],
        "uncertainties": ["Synthetic demo only."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    spec_p = work / "code-spec.json"
    spec_p.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    return in_dir, work, out, spec_p


def run_probes() -> int:
    results = []
    # Probe 1: .fillna(0) silent error
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec_p = _base_setup(pathlib.Path(d))
        bad_script = work / "analysis.py"
        bad_script.write_text(bad_script.read_text(encoding="utf-8") + "\n# simulated helper\ndef _bad(df):\n    return df.fillna(0)\n", encoding="utf-8")
        r = _run_cli(["build", "--spec", str(spec_p), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = r.returncode == 1 and val["checks"]["code_anti_silent_error_hygiene"] == "WARN"
        results.append(("probe1_silent_fillna_zero", ok))

    # Probe 2: write into /input/
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec_p = _base_setup(pathlib.Path(d))
        bad_script = work / "analysis.py"
        bad_script.write_text(bad_script.read_text(encoding="utf-8") + "\ndef _mutate():\n    open('/input/dataset.csv', 'w').write('x')\n", encoding="utf-8")
        r = _run_cli(["build", "--spec", str(spec_p), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = r.returncode == 1 and val["checks"]["code_anti_silent_error_hygiene"] == "WARN"
        results.append(("probe2_write_input_blocked", ok))

    # Probe 3: parametric test without assumption disclosure
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec_p = _base_setup(pathlib.Path(d))
        bad_script = work / "analysis.py"
        bad_script.write_text(bad_script.read_text(encoding="utf-8") + "\ndef _param():\n    return 'ttest_ind'\n", encoding="utf-8")
        r = _run_cli(["build", "--spec", str(spec_p), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = r.returncode == 1 and val["checks"]["statistical_assumption_disclosure"] == "WARN"
        results.append(("probe3_parametric_without_assumptions", ok))

    # Probe 4: claimed-vs-live metric drift
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec_p = _base_setup(pathlib.Path(d))
        spec = json.loads(spec_p.read_text(encoding="utf-8"))
        spec["executed_scripts"][0]["verified_metrics"] = [{"metric": "overall_mean_mpa", "expected_value": 27.5}]
        spec_p.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        r = _run_cli(["build", "--spec", str(spec_p), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = r.returncode == 1 and val["checks"]["claimed_vs_live_metrics"] == "WARN"
        results.append(("probe4_metric_drift_caught", ok))

    # Probe 5: row accounting mismatch
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec_p = _base_setup(pathlib.Path(d))
        spec = json.loads(spec_p.read_text(encoding="utf-8"))
        spec["row_accounting"] = [{"dataset": "dataset.csv", "rows_raw": 8, "rows_dropped_or_dedup": 1, "rows_analyzed": 5}]
        spec_p.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        r = _run_cli(["build", "--spec", str(spec_p), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = r.returncode == 1 and val["checks"]["row_accounting_exact"] == "WARN"
        results.append(("probe5_row_accounting_mismatch", ok))

    # Probe 6: missing execution receipt
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec_p = _base_setup(pathlib.Path(d))
        spec = json.loads(spec_p.read_text(encoding="utf-8"))
        spec["executed_scripts"][0]["run_id"] = "unexecuted_run"
        spec_p.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        r = _run_cli(["build", "--spec", str(spec_p), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
        val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
        ok = r.returncode == 1 and val["checks"]["live_execution_receipts"] == "WARN"
        results.append(("probe6_missing_receipt_caught", ok))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
