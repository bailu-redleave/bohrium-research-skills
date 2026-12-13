---
name: reading-benchmark-evaluator
description: Source-conditioned scientific reading benchmark authoring, 0/1/2 item-level rubric scoring, end-to-end item-to-output-to-quote traceability, exact category aggregate reconciliation, failure-case library management, and version comparability governance. Use when constructing or auditing scientific reading benchmarks, scoring agent outputs against paragraph/table sources, and analyzing failure modes without altering original source bytes.
---

# Reading Benchmark Evaluator (`v2.0.0`)

Build, score, and audit reproducible scientific reading benchmarks — guaranteeing every item card is gradable (0/1/2 rubric), source-grounded verbatim, traceable to raw outputs, mathematically reconciled, and linked to targeted failure-case regressions without modifying original source bytes.

## Fast 2-Step Workflow

### Step 1: Inventory Sources & Benchmark Workorder (`init`)

```bash
python3 /skills/weekly-skill/scripts/bench_eval_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/sources-inventory.csv`. Inspect the benchmark workorder (e.g., four-item source-conditioned benchmark-DRAFT tasks), paragraph/table scientific texts, SHA-256 hashes, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Benchmark Spec & Build Verified Bundle (`build`)

Update `/app/work/bench-spec.starter.json` -> `/app/work/bench-spec.json`:
- **`run_config`**: Pin `prompt_version`, `tool_permissions`, `budget_spec`, and `repeats`.
- **`item_cards[]`**: Define every item with `item_id`, `task_type`, `source_rel`, `question_or_prompt`, `reference_answer`, verbatim `evidence_quote` grounded in `source_rel`, explicit `scoring_rubric_0_1_2` (`{"0": ..., "1": ..., "2": ...}`), `difficulty`, and `data_license_note`.
- **`evaluation_mode`** & **`scorecard[]`**: Use `"benchmark_draft_only"` with `scorecard: []` whenever authoring a benchmark-DRAFT workorder without supplied candidate outputs (NEVER fabricate fake candidate runs or synthetic 0/1/2 scores!). When `/input/` supplies actual candidate outputs to grade, use `"evaluate_candidate_outputs"` and score every item card (`0/1/2`) with `raw_output_ref` and factual `grading_rationale`.
- **`summary_metrics`**: Set `reported_total_score` and `reported_max_score` matching exact sums (verified deterministically by the engine).
- **`failure_cases[]`**: Log every sub-perfect item (`score_0_1_2 < 2`) with `item_id`, `error_type`, `root_cause`, and `targeted_regression_action`.
- **`version_diff`** & **`contract_fields`**: State `previous_version`, `current_version`, `changes[]`, `historical_scores_comparable` (`true`/`false`), `comparability_note`, and any custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/bench_eval_engine.py build \
  --spec /app/work/bench-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output
```

Default non-blocking build (`rc=0`); inspect `/app/output/validation.json`, fix any flagged issue, and rebuild until `PASS`.

## Non-Negotiable Benchmark Governance Rules

1. **Preserve Original Source Bytes**: Never alter any file under `/input/`; SHA-256 immutability is checked on every build.
2. **Verbatim Grounded Item Cards**: Every item's `evidence_quote` must ground losslessly in its source paragraph/table text.
3. **Traceable 0/1/2 Scoring & Exact Aggregates**: Every `item_id` must trace from card -> raw output -> 0/1/2 score -> rationale, and every sub-perfect item (`< 2`) must enter `failure_cases[]`.
4. **Honest Scope & Evaluation Boundaries**: Explicitly note that provided sources are paragraph/table text (not PDF-pixel gold) and that technical synthetic checker logs are neither official DSH platform scores nor independent semantic validation.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with item cards, 0/1/2 scorecard, per-task-type aggregates, failure cases, version diff, and scorecard)
- `benchmark-report.md`, `scorecard.csv`, `benchmark-manifest.json`, `operations-log.json`, `validation.json`
- Standalone `verify_benchmark.py` (re-verifies 0/1/2 score bounds, aggregate arithmetic, item traceability, and input SHA-256 immutability)

In your final reply, concisely summarize the item cards, 0/1/2 per-item and category scores, logged failure cases and regression actions, version comparability status, honest scope boundaries, and `/app/output/` deliverables.
