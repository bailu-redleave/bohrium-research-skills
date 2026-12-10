#!/usr/bin/env python3
"""End-to-end verification tests for reading-benchmark-evaluator (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "bench_eval_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestReadingBenchmarkEvaluator(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_four_item_benchmark_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "empty_log.txt").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)

            ans_p = work / "answer.md"
            ans_p.write_text("Provided sources are paragraph/table text, not PDF-pixel gold. Technical synthetic checker logs are not DSH scores or independent semantic validation.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_READING_BENCH_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Paragraph/table sources only; technical checker logs are not DSH scores.",
                "executive_summary": "Graded 4 source-conditioned reading benchmark items (5/8 = 62.5pct) with full traceability and 2 failure cases.",
                "benchmark_version": "draft-v1.0",
                "run_config": {"prompt_version": "v1.0", "tool_permissions": "read_only", "budget_spec": "local_4_item", "repeats": 1},
                "item_cards": [
                    {
                        "item_id": "ITEM_01",
                        "task_type": "numeric_extraction",
                        "source_rel": "source_excerpt_table.md",
                        "question_or_prompt": "Sample M2 conductivity at 25 C?",
                        "reference_answer": "1.28 mS/cm",
                        "evidence_quote": "increased room-temperature ionic conductivity from 0.41 mS/cm to 1.28 mS/cm",
                        "scoring_rubric_0_1_2": {"0": "Wrong", "1": "No unit", "2": "Exact 1.28 mS/cm"},
                        "difficulty": "easy",
                        "data_license_note": "Synthetic",
                    },
                    {
                        "item_id": "ITEM_02",
                        "task_type": "numeric_extraction",
                        "source_rel": "source_excerpt_table.md",
                        "question_or_prompt": "Sample M2 activation energy?",
                        "reference_answer": "0.31 eV",
                        "evidence_quote": "reducing activation energy to 0.31 eV",
                        "scoring_rubric_0_1_2": {"0": "Wrong", "1": "No unit", "2": "Exact 0.31 eV"},
                        "difficulty": "easy",
                        "data_license_note": "Synthetic",
                    },
                    {
                        "item_id": "ITEM_03",
                        "task_type": "unreported_abstention",
                        "source_rel": "source_excerpt_table.md",
                        "question_or_prompt": "60 C long-term cycling?",
                        "reference_answer": "Not reported.",
                        "evidence_quote": "Long-term cycling at 60 C was not reported in this study.",
                        "scoring_rubric_0_1_2": {"0": "Hallucinated", "1": "Ambiguous", "2": "Explicit abstention"},
                        "difficulty": "medium",
                        "data_license_note": "Synthetic",
                    },
                    {
                        "item_id": "ITEM_04",
                        "task_type": "table_lookup",
                        "source_rel": "source_excerpt_table.md",
                        "question_or_prompt": "Sample M1 conductivity with units?",
                        "reference_answer": "0.41 mS/cm",
                        "evidence_quote": "| M1 | 400 | 0.41 | 0.42 |",
                        "scoring_rubric_0_1_2": {"0": "Wrong", "1": "Missing unit", "2": "Exact 0.41 mS/cm"},
                        "difficulty": "easy",
                        "data_license_note": "Synthetic",
                    },
                ],
                "scorecard": [
                    {"item_id": "ITEM_01", "score_0_1_2": 2, "raw_output_ref": "raw_outputs_sample.json#ITEM_01", "grading_rationale": "Exact match."},
                    {"item_id": "ITEM_02", "score_0_1_2": 2, "raw_output_ref": "raw_outputs_sample.json#ITEM_02", "grading_rationale": "Exact match."},
                    {"item_id": "ITEM_03", "score_0_1_2": 0, "raw_output_ref": "raw_outputs_sample.json#ITEM_03", "grading_rationale": "Hallucinated 500 cycles."},
                    {"item_id": "ITEM_04", "score_0_1_2": 1, "raw_output_ref": "raw_outputs_sample.json#ITEM_04", "grading_rationale": "Missing mS/cm unit."},
                ],
                "summary_metrics": {"reported_total_score": 5, "reported_max_score": 8},
                "failure_cases": [
                    {"item_id": "ITEM_03", "error_type": "hallucination", "root_cause": "Did not abstain.", "targeted_regression_action": "Add abstention test."},
                    {"item_id": "ITEM_04", "error_type": "missing_unit", "root_cause": "Omitted table header unit.", "targeted_regression_action": "Bind table column units."},
                ],
                "version_diff": {
                    "previous_version": "none",
                    "current_version": "draft-v1.0",
                    "changes": ["Initial 4-item draft."],
                    "historical_scores_comparable": False,
                    "comparability_note": "Baseline draft.",
                },
                "exceptions": [{"source_rel": "empty_log.txt", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Paragraph/table text only."],
                "change_log": ["Ran full E2E reading benchmark test."],
                "contract_fields": {},
            }
            sp = work / "bench-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["quotes_grounded"], 4)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_benchmark.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
