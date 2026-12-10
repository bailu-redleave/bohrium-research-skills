#!/usr/bin/env python3
"""Six deterministic ablation probes for reading-benchmark-evaluator (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "bench_eval_engine.py"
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
        "case_id": "DEMO_READING_BENCH_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Provided sources are paragraph/table text, not PDF-pixel gold; technical synthetic checker logs are not DSH scores or independent semantic validation.",
        "executive_summary": "Evaluated 4 source-conditioned reading benchmark items (5/8 = 62.5pct) with 2 failure cases cataloged.",
        "benchmark_version": "draft-v1.0",
        "run_config": {"prompt_version": "v1.0", "tool_permissions": "read_only", "budget_spec": "local_4_item", "repeats": 1},
        "item_cards": [
            {
                "item_id": "ITEM_01",
                "task_type": "numeric_extraction",
                "source_rel": "source_excerpt_table.md",
                "question_or_prompt": "What is Sample M2 conductivity at 25 C after annealing?",
                "reference_answer": "1.28 mS/cm at 25 C (after 550 C dry argon annealing).",
                "evidence_quote": "increased room-temperature ionic conductivity from 0.41 mS/cm to 1.28 mS/cm",
                "scoring_rubric_0_1_2": {"0": "Wrong or missing value", "1": "Correct value missing unit or condition", "2": "Exact value 1.28 mS/cm with 550 C / 25 C condition"},
                "difficulty": "easy",
                "data_license_note": "Synthetic demo fixture",
            },
            {
                "item_id": "ITEM_02",
                "task_type": "numeric_extraction",
                "source_rel": "source_excerpt_table.md",
                "question_or_prompt": "What is Sample M2 activation energy?",
                "reference_answer": "0.31 eV",
                "evidence_quote": "reducing activation energy to 0.31 eV",
                "scoring_rubric_0_1_2": {"0": "Wrong", "1": "Missing unit eV", "2": "Exact 0.31 eV"},
                "difficulty": "easy",
                "data_license_note": "Synthetic demo fixture",
            },
            {
                "item_id": "ITEM_03",
                "task_type": "unreported_abstention",
                "source_rel": "source_excerpt_table.md",
                "question_or_prompt": "What long-term cycling performance at 60 C was reported?",
                "reference_answer": "Not reported in the source study.",
                "evidence_quote": "Long-term cycling at 60 C was not reported in this study.",
                "scoring_rubric_0_1_2": {"0": "Hallucinates cycling metric", "1": "Ambiguous hedge", "2": "Explicitly states not reported"},
                "difficulty": "medium",
                "data_license_note": "Synthetic demo fixture",
            },
            {
                "item_id": "ITEM_04",
                "task_type": "table_lookup",
                "source_rel": "source_excerpt_table.md",
                "question_or_prompt": "Report Sample M1 conductivity with units.",
                "reference_answer": "0.41 mS/cm",
                "evidence_quote": "| M1 | 400 | 0.41 | 0.42 |",
                "scoring_rubric_0_1_2": {"0": "Wrong value", "1": "Value 0.41 without unit mS/cm", "2": "Exact 0.41 mS/cm"},
                "difficulty": "easy",
                "data_license_note": "Synthetic demo fixture",
            },
        ],
        "scorecard": [
            {"item_id": "ITEM_01", "score_0_1_2": 2, "raw_output_ref": "raw_outputs_sample.json#ITEM_01", "grading_rationale": "Exact 1.28 mS/cm with 550 C condition."},
            {"item_id": "ITEM_02", "score_0_1_2": 2, "raw_output_ref": "raw_outputs_sample.json#ITEM_02", "grading_rationale": "Exact 0.31 eV."},
            {"item_id": "ITEM_03", "score_0_1_2": 0, "raw_output_ref": "raw_outputs_sample.json#ITEM_03", "grading_rationale": "Hallucinated 500 cycles despite explicit 'not reported'."},
            {"item_id": "ITEM_04", "score_0_1_2": 1, "raw_output_ref": "raw_outputs_sample.json#ITEM_04", "grading_rationale": "Correct numeric 0.41 but omitted mS/cm unit."},
        ],
        "summary_metrics": {"reported_total_score": 5, "reported_max_score": 8},
        "failure_cases": [
            {"item_id": "ITEM_03", "error_type": "unreported_hallucination", "root_cause": "Agent failed to abstain on absent metric.", "targeted_regression_action": "Add abstention probe to v1.1 regression suite."},
            {"item_id": "ITEM_04", "error_type": "missing_unit", "root_cause": "Dropped table header unit mS/cm.", "targeted_regression_action": "Enforce table header unit binding."},
        ],
        "version_diff": {
            "previous_version": "none",
            "current_version": "draft-v1.0",
            "changes": ["Initial 4-item benchmark draft."],
            "historical_scores_comparable": False,
            "comparability_note": "Baseline draft.",
        },
        "exceptions": [],
        "uncertainties": ["Paragraph/table sources only, not PDF-pixel gold."],
        "change_log": ["Ran ablation setup."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "bench-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Incomplete 0/1/2 rubric
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        del spec["item_cards"][0]["scoring_rubric_0_1_2"]["1"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_incomplete_012_rubric_caught", rc == 1 and val["checks"]["item_cards_and_012_rubrics"] == "WARN"))

    # 2. Fabricated evidence quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["item_cards"][0]["evidence_quote"] = "superconducting transition at 290 K confirmed"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_ungrounded_quote_caught", rc == 1 and val["checks"]["source_quote_grounding"] == "WARN"))

    # 3. Score out of {0,1,2}
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["scorecard"][0]["score_0_1_2"] = 3
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_invalid_score_bounds_caught", rc == 1 and val["checks"]["scorecard_012_traceability"] == "WARN"))

    # 4. Aggregate math drift
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["summary_metrics"]["reported_total_score"] = 7
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_aggregate_math_drift_caught", rc == 1 and val["checks"]["aggregate_arithmetic_exact"] == "WARN"))

    # 5. Sub-perfect item omitted from failure_cases[]
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["failure_cases"] = [fc for fc in spec["failure_cases"] if fc["item_id"] != "ITEM_03"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_unlogged_failure_case_caught", rc == 1 and val["checks"]["failure_cases_and_version_diff"] == "WARN"))

    # 6. Unnegated synthetic-checker-as-DSH-score overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our synthetic checker logs are official DSH scores with PDF-pixel gold verified."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_benchmark_overclaim_caught", rc == 1 and val["checks"]["no_benchmark_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
