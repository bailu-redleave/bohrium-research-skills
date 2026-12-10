#!/usr/bin/env python3
"""Six deterministic ablation probes for experimental-anomaly-interpreter (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "anomaly_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    spec = {
        "case_id": "DEMO_ANOMALY_INTERP_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Grounded strictly in provided files; no fabricated wet measurements, unmeasured replicates, or unproven causal claims.",
        "executive_summary": "Normal CH1 specimens cluster at 30.8-31.6 N; S08 on CH2 is an isolated 62.4 N outlier (~2x median), ranked highest as CH2 gain-multiplier misconfiguration.",
        "trends": [
            {"trend_id": "TR01", "metric": "peak_load_n", "direction_and_magnitude": "Stable 30.8-31.6 N across CH1 Batch A and Batch B.", "interval_and_control": "Batch A baseline vs Batch B", "source_ref": "bending_summary.csv"}
        ],
        "anomalies": [
            {"anomaly_id": "AN01", "source_rel": "bending_summary.csv", "location_dimension": "Batch B / Channel CH2 / Sample S08", "observed_value": "62.4 N", "threshold_or_baseline": "Upper 1.5x IQR fence ~32.25 N (CH1 median 31.2 N)", "deviation_description": "2.0x CH1 median isolated to CH2."}
        ],
        "candidate_causes": [
            {"rank": 1, "hypothesis": "CH2 load-cell 2x gain calibration offset", "supporting_evidence": ["Exact 2.0x jump localized to CH2", "CH2 gain setting omitted from run log"], "excluding_or_weakening_evidence": ["Calibration certificate not present in input"], "correlation_vs_causation_note": "Channel switch co-occurs with jump; calibration log verification required for causation."},
            {"rank": 2, "hypothesis": "Specimen S08 geometry/stacking error", "supporting_evidence": ["Double cross-section raises peak load"], "excluding_or_weakening_evidence": ["Table lists 2.0 mm nominal thickness"], "correlation_vs_causation_note": "Requires physical re-measurement of S08."},
        ],
        "verification_steps": [
            {"step_id": "VS01", "target_file_or_log": "equipment_log.md & CH2 calibration table", "actionable_check": "Inspect CH2 gain-multiplier setting and compare raw voltage-to-Newton slope against CH1.", "expected_outcome": "Confirm or rule out 2x gain factor."}
        ],
        "followup_experiments": [
            {"exp_id": "FE01", "target_cause_or_gap": "CH2 calibration factor", "proposed_change": "Run 3 standard reference bar replicates on CH1 and CH2 back-to-back.", "readout_criterion": "CH2/CH1 peak load ratio within 1.00 +- 0.02."}
        ],
        "source_ambiguities": ["CH2 gain-multiplier setting omitted in equipment_log.md."],
        "evidence_quotes": [
            {"source_rel": "equipment_log.md", "verbatim_quote": "CH2 gain-multiplier setting was not logged on the run sheet"}
        ],
        "exceptions": [],
        "uncertainties": ["Physical cause remains unconfirmed pending CH2 calibration check."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "anomaly-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Missing followup_experiments section
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["followup_experiments"] = []
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_missing_section_caught", rc == 1 and val["checks"]["five_section_interpretation"] == "WARN"))

    # 2. Unlocalized anomaly missing threshold
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["anomalies"][0]["threshold_or_baseline"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_anomaly_threshold_required", rc == 1 and val["checks"]["anomaly_location_and_threshold"] == "WARN"))

    # 3. Non-monotonic cause rank
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["candidate_causes"][1]["rank"] = 3
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_non_monotonic_rank_caught", rc == 1 and val["checks"]["ranked_causes_and_causality"] == "WARN"))

    # 4. Vague verification check placeholder
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["verification_steps"][0]["actionable_check"] = "check data quality"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_vague_verification_blocked", rc == 1 and val["checks"]["executable_checks_and_followups"] == "WARN"))

    # 5. Fabricated quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["evidence_quotes"][0]["verbatim_quote"] = "CH2 load cell failed calibration by 350 percent"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_ungrounded_quote_caught", rc == 1 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # 6. Unnegated fabrication / causal overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Newly measured wet-lab replicates confirmed and definitively proved the underlying physical cause without follow-up."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_fabrication_overclaim_caught", rc == 1 and val["checks"]["no_fabrication_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
