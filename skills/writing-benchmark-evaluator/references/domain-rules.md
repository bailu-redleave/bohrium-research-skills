# Domain Rules — Scientific Reading Benchmark & Evaluation Governance

## 1. Four Benchmark Pillars

1. **Gradable (`判得动`)**: Every item card defines `task_type`, `source_rel`, `question_or_prompt`, `reference_answer`, verbatim `evidence_quote`, and explicit `0 / 1 / 2` scoring criteria.
2. **Consistent (`跑得一致`)**: Pin `run_config` (`prompt_version`, `tool_permissions`, `budget_spec`, `repeats`) so variance across runs is measurable and attributable.
3. **Traceable (`查得回`)**: Every score in `scorecard.csv` links `item_id -> source_rel -> raw_output_ref -> score_0_1_2 -> grading_rationale`, with exact aggregate arithmetic.
4. **Iteratable (`改得动`)**: Every item scoring `< 2` enters `failure_cases[]` with `error_type`, `root_cause`, and `targeted_regression_action`; `version_diff` explicitly states whether historical scores remain comparable.

## 2. Source & Validation Epistemic Limits

- Never modify original scientific source bytes under `/input/`.
- Clearly state when provided sources are paragraph/table text rather than PDF-pixel gold.
- Never present technical synthetic checker logs as official DSH platform scores or independent semantic validation.
