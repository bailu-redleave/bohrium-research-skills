---
name: writing-benchmark-evaluator
description: Source-conditioned academic writing benchmark authoring, 0/1/2 rubric scoring (with explicit benchmark_draft_only vs evaluate_candidate_outputs modes), end-to-end item-to-output-to-quote traceability, exact category aggregate reconciliation, failure-case taxonomy, and version comparability governance. Use when constructing or auditing academic writing benchmarks without altering source bytes or fabricating candidate scores.
---

# Academic Writing Benchmark Evaluator (`v2.0.0`)

Design, score, and audit reproducible academic writing benchmarks — ensuring every writing task card has explicit, gradable 0/1/2 criteria grounded verbatim in `/input/` scientific materials, cleanly separating benchmark-DRAFT authoring from candidate-output scoring, reconciling exact aggregates, and cataloging failure cases without altering source bytes or fabricating synthetic runs.

## Fast 2-Step Workflow

### Step 1: Inventory Source Materials & Benchmark Workorder (`init`)

```bash
python3 /skills/weekly-skill/scripts/bench_eval_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/sources-inventory.csv`. Inspect the writing benchmark workorder, source papers/drafts/rubrics, SHA-256 hashes, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Writing Benchmark Spec & Build Verified Bundle (`build`)

Update `/app/work/bench-spec.starter.json` -> `/app/work/bench-spec.json`:
- **`run_config`**: Pin `prompt_version`, `tool_permissions`, `budget_spec`, and `repeats`.
- **`item_cards[]`**: Author every academic writing benchmark item (`item_id`, `task_type` such as drafting/revision/evidence-binding/formatting/translation, `source_rel`, `question_or_prompt`, `reference_answer`, verbatim `evidence_quote` grounded in `source_rel`, explicit `scoring_rubric_0_1_2` `{"0": ..., "1": ..., "2": ...}`, `difficulty`, `data_license_note`).
- **`evaluation_mode`** & **`scorecard[]`**:
  - Use `"benchmark_draft_only"` with `scorecard: []` when authoring a benchmark-DRAFT workorder with no supplied candidate outputs (NEVER invent synthetic candidate runs or fabricated 0/1/2 scores!).
  - Use `"evaluate_candidate_outputs"` when `/input/` supplies actual candidate writing outputs to grade, scoring every item (`0/1/2`) with `raw_output_ref` and evidence-bound `grading_rationale`.
- **`summary_metrics`**: Reconcile `reported_total_score` and `reported_max_score` deterministically against item scores.
- **`failure_cases[]`**: Catalog every sub-perfect writing item (`score_0_1_2 < 2`) with `item_id`, `error_type`, `root_cause`, and `targeted_regression_action`.
- **`version_diff`** & **`contract_fields`**: Track `previous_version`, `current_version`, `changes[]`, `historical_scores_comparable`, `comparability_note`, and any extra keys required by `/input/case.json`.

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

Resolve any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Benchmark Governance Rules

1. **Preserve Original Source Bytes**: Never alter any file under `/input/`; SHA-256 immutability is enforced on every build.
2. **Honest Dual-Mode Discipline**: Never fabricate candidate writing scores when authoring a draft benchmark (`benchmark_draft_only`); never omit `raw_output_ref` when scoring real outputs (`evaluate_candidate_outputs`).
3. **Verbatim Grounded Rubrics**: Anchor every writing task card's `evidence_quote` losslessly in its source text and make 0/1/2 rubric criteria objectively gradable.
4. **Honest Platform Boundaries**: Distinguish technical script validation from official DSH platform scoring and independent human expert review.

## Deliverables Under `/app/output/`

- `result.json`, `benchmark-report.md`, `scorecard.csv`, `benchmark-manifest.json`, `operations-log.json`, `validation.json`
- Standalone `verify_benchmark.py` (verifies 0/1/2 bounds, aggregate sums, item traceability, and input SHA-256 immutability)

In your final reply, concisely summarize authored writing item cards and 0/1/2 rubrics, evaluation mode and aggregate scores (if candidate outputs were provided), logged failure cases, version comparability, and `/app/output/` deliverables.

> **Non-blocking convergence (`v2.0.0`)**: Default `build` emits full deliverables with `rc=0` and logs diagnostics to `validation.json` for targeted one-pass cleanup.
