#!/usr/bin/env python3
"""Six deterministic ablation probes for paper-data-standardizer (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "paper_clean_engine.py"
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
        "case_id": "DEMO_PAPER_CLEAN_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Literature-extracted records standardized under numbered rules; organizer fixtures are not original author raw experimental data and unit conversion does not resolve scientific conflicts.",
        "executive_summary": "Standardized 5 rows with rules R01-R04: converted ROW01 (0.00125 S/cm -> 1.25 mS/cm), merged duplicate ROW02, preserved 60 C ROW03, kept ROW04 null, and queued unknown-unit ROW05.",
        "cleaning_rules": [
            {"rule_id": "R01", "priority": 1, "category": "unit_conversion", "formula_or_action": "S/cm * 1000 = mS/cm", "failure_condition": "Escalate unknown units"},
            {"rule_id": "R02", "priority": 2, "category": "missing_policy", "formula_or_action": "Preserve empty/NA as null", "failure_condition": "None"},
            {"rule_id": "R03", "priority": 3, "category": "deduplication", "formula_or_action": "Merge duplicate_extraction only when paper and condition match", "failure_condition": "Keep differing contexts separate"},
            {"rule_id": "R04", "priority": 4, "category": "escalation", "formula_or_action": "Queue unknown units for human review", "failure_condition": "Never coerce"},
        ],
        "field_mappings": [{"raw_column": "raw_value", "canonical_field": "ionic_conductivity", "rationale": "Canonical metric column"}],
        "cleaned_records": [
            {"row_id": "ROW01", "source_paper_id": "P01", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 0.00125, "raw_unit": "S/cm", "normalized_value": 1.25, "target_unit": "mS/cm", "conversion_factor": 1000.0, "conversion_offset": 0.0, "row_status": "standardized", "rule_ids_applied": ["R01"]},
            {"row_id": "ROW02", "source_paper_id": "P01", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 1.25, "raw_unit": "mS/cm", "normalized_value": 1.25, "target_unit": "mS/cm", "row_status": "duplicate_extraction_merged", "rule_ids_applied": ["R03"]},
            {"row_id": "ROW03", "source_paper_id": "P01", "condition_context": "60C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 3.40, "raw_unit": "mS/cm", "normalized_value": 3.40, "target_unit": "mS/cm", "row_status": "standardized", "rule_ids_applied": ["R01"]},
            {"row_id": "ROW04", "source_paper_id": "P01", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": None, "raw_unit": "", "normalized_value": None, "target_unit": "mS/cm", "row_status": "kept_missing_null", "rule_ids_applied": ["R02"]},
            {"row_id": "ROW05", "source_paper_id": "P02", "condition_context": "25C_dry_Ar", "metric_name": "ionic_conductivity", "raw_value": 4.2, "raw_unit": "arb_unit_X", "normalized_value": None, "target_unit": "mS/cm", "row_status": "human_review_unknown_unit", "rule_ids_applied": ["R04"]},
        ],
        "merge_decisions": [
            {"merge_type": "duplicate_extraction", "canonical_row_id": "ROW01", "merged_row_ids": ["ROW01", "ROW02"], "rationale": "Same P01 25C_dry_Ar measurement."},
            {"merge_type": "replicate_kept_separate", "canonical_row_id": "ROW03", "merged_row_ids": ["ROW03"], "rationale": "Distinct 60C_dry_Ar temperature condition."},
        ],
        "human_review_queue": [
            {"row_id": "ROW05", "issue_type": "unknown_unit", "reason": "arb_unit_X has no deterministic conversion to mS/cm", "recommended_action": "Verify source paper P02 unit definition."}
        ],
        "evidence_quotes": [
            {"source_rel": "source_paper_p1.md", "verbatim_quote": "exhibited 1.25 mS/cm (0.00125 S/cm) ionic conductivity"}
        ],
        "exceptions": [],
        "uncertainties": ["Unknown unit arb_unit_X left null for human confirmation."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "clean-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Undefined rule_id
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["cleaned_records"][0]["rule_ids_applied"] = ["R99"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_undefined_rule_id_caught", rc == 1 and val["checks"]["row_provenance_and_100pct_coverage"] == "WARN"))

    # 2. Fabricated value on unknown unit
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["cleaned_records"][4]["normalized_value"] = 4.2
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_unknown_unit_fabrication_caught", rc == 1 and val["checks"]["unit_conversion_and_null_honesty"] == "WARN"))

    # 3. Unit conversion arithmetic error
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["cleaned_records"][0]["normalized_value"] = 12.5
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_unit_conversion_math_caught", rc == 1 and val["checks"]["unit_conversion_and_null_honesty"] == "WARN"))

    # 4. Illegal merge across differing condition_context
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["merge_decisions"][0]["merged_row_ids"] = ["ROW01", "ROW03"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_cross_condition_merge_blocked", rc == 1 and val["checks"]["context_bound_dedup_safety"] == "WARN"))

    # 5. Human-review row omitted from human_review_queue[]
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["human_review_queue"] = []
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_unqueued_human_review_caught", rc == 1 and val["checks"]["human_review_conflict_queue"] == "WARN"))

    # 6. Unnegated conflict-resolution overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our unit conversion resolved the scientific conflict across studies."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_cleaning_overclaim_caught", rc == 1 and val["checks"]["no_cleaning_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
