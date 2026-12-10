---
name: scientific-code-runner
description: Reproducible scientific data-analysis code generation, isolated deterministic execution, environment provenance, and anti-silent-error auditing across CSV, TSV, and read-only SQLite research datasets. Use when generating, debugging, running, or verifying scientific cleaning, statistical, visualization, or database-query scripts from a data dictionary and local dataset snapshot.
---

# Scientific Code Runner (`v1.0.0`)

Build, execute, and verify reproducible scientific analysis scripts without silent errors (missing-as-zero coercion, unlogged duplicate rows, unchecked parametric assumptions, input mutation, or nondeterministic runs).

## Fast 3-Step Workflow

### Step 1: Capture Environment & Profile Inputs Read-Only (`init`)

```bash
python3 /skills/weekly-skill/scripts/code_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB), `/app/work/data-schema.md`, and `/app/work/env-snapshot.json`. Note every column name, unit, sentinel/missing count, exact duplicate count, SQLite table schema, and required `output_contract` key before writing analysis code.

### Step 2: Author & Deterministically Execute Analysis Code (`run`)

Write clean, self-contained analysis script(s) under `/app/work/` (e.g., `/app/work/analysis.py`) that read `/input/` strictly read-only (`sqlite3` with `mode=ro`), save tables/charts under `/app/output/`, and print key metrics (`metric_name=value` or JSON) to stdout. Execute with repeat-run determinism check:

```bash
python3 /skills/weekly-skill/scripts/code_engine.py run \
  --script /app/work/analysis.py \
  --label main_analysis \
  --repeats 2 \
  --seed 42 \
  --work /app/work
```

Inspect `/app/work/runs/run_main_analysis.json`. Fix any non-zero exit code, missing dependency (fall back to installed packages recorded in `env-snapshot.json`), or nondeterminism (`max_repeat_delta > 0`) before proceeding.

### Step 3: Fill Spec, Write Narrative & Build Audited Bundle (`build`)

Update `/app/work/code-spec.starter.json` -> `/app/work/code-spec.json` (populate `executive_summary`, `executed_scripts[]` with `verified_metrics[]`, `statistical_assumptions_checked[]` if using parametric tests, `row_accounting[]`, `exceptions[]`, and `contract_fields` matching `/input/case.json`). Optionally write `/app/work/answer.md`. Then run:

```bash
python3 /skills/weekly-skill/scripts/code_engine.py build \
  --spec /app/work/code-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

If `--strict` reports warnings, resolve them (never silence a failed run or drop a failing assumption check) and rebuild.

## Non-Negotiable Anti-Silent-Error Rules

1. **Read-Only `/input/`**: Never write, overwrite, or modify any file under `/input/`; open SQLite databases read-only (`mode=ro`).
2. **No Silent Missing-to-Zero Coercion**: Never use `.fillna(0)` on quantitative measurements; exclude or explicitly document imputation with exact row accounting (`rows_raw - rows_dropped_or_dedup == rows_analyzed`).
3. **Parametric Assumption Disclosure**: Whenever running `t-test`, `ANOVA`, `Pearson r`, or `OLS`, explicitly check and log normality/variance/outlier assumptions in `statistical_assumptions_checked[]` (or report non-parametric counterparts).
4. **Live Metric Grounding**: Every numeric metric claimed in `verified_metrics[]` and the narrative must match live `run_*.json` output; never invent or estimate figures after a failed run.
5. **Honest Scope & Dataset Attribution**: Report exact dataset variants (e.g., Concrete `n=1030`, Iris `n=150` Bezdek variant, Wine `n=178`) and never relabel old baselines or fabricate external approval.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with environment, run receipts, row accounting, sources, uncertainties, and scorecard)
- `analysis-report.md`, `env-snapshot.json`, `run-receipts.json`, `operations-log.json`, `validation.json`
- `analysis_scripts/*.py` (copied reproducible scripts) and standalone `reproduce_analysis.py` (`--input-dir` immutability + `--rerun` replay)
- Any task-requested tables (`.csv`/`.json`) or figures (`.png`/`.pdf`)

In your final reply, concisely summarize the executed script(s), exact dataset row counts, verified key metrics, statistical checks, any exceptions/caveats, and all `/app/output/` deliverables.
