---
name: scientific-data-analysis-suite
description: "Comprehensive scientific data analysis, SQLite querying, and deterministic hypothesis-testing suite for attributed datasets (including UCI Concrete 1030, Iris Bezdek 150, Wine 178 snapshots and SQLite databases). Computes descriptive, Welch t, Mann-Whitney U, ANOVA, Kruskal-Wallis, Pearson/Spearman, OLS regression, Chi-square, effect sizes, 95pct CIs, and Holm-Bonferroni corrections with strict dataset-provenance honesty."
---

# Scientific Data Analysis Suite (`scientific-data-analysis-suite` v1.0.0)

Execute reproducible, assumption-checked statistical analyses directly on `/input/` scientific tables and SQLite databases — binding every conclusion to exact row counts (`N`), computed test statistics, effect sizes, 95% confidence intervals, Holm-Bonferroni adjusted p-values, and honest non-causal/provenance boundaries without fabricating numbers or relabeling legacy baselines.

## Fast 2-Step Workflow

### Step 1: Profile CSV/TSV Tables & Read-Only SQLite Databases (`init`)

```bash
python3 /skills/weekly-skill/scripts/stats_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/data-profile.json`. Inspect exact table row counts (e.g., Concrete `1030`, Iris Bezdek variant `150`, Wine `178`), SQLite table schemas, duplicate rows, missingness percentages, skewness/kurtosis normality flags, IQR outliers, zero-variance columns, and `/input/case.json` `output_contract`.

### Step 2: Populate Statistical Spec & Execute Deterministic Analyses (`build`)

Update `/app/work/stats-spec.starter.json` -> `/app/work/stats-spec.json`:
- **`study_design`**: Set honestly (`observational_dataset` unless experimental randomization is verified in `/input/`).
- **`cleaning_rules[]`**: Explicitly document missing-value, duplicate-row, outlier, and unit handling (never silently drop or impute rows).
- **`analyses[]`**: Configure real computations executed directly against `/input/` (`source_rel`, optional `table_name`, optional `deduplicate_exact`, exact `reported_n`):
  - `descriptive` (mean/SD/95% CI, median/IQR, skewness, kurtosis, outliers, grouped by `group_col`),
  - `two_group_comparison` (auto-checks normality & variance ratio; emits both Welch `t` + Hedges' `g`/Cohen's `d` + 95% CI and Mann-Whitney `U` + rank-biserial `r`),
  - `multi_group_comparison` (emits both one-way ANOVA + `eta^2`/`omega^2` and Kruskal-Wallis + `epsilon^2`),
  - `correlation` (Pearson `r` + Fisher-z 95% CI and Spearman `rho`),
  - `ols_regression` (simple/multiple OLS `R^2`, adj-`R^2`, `F`, RMSE, per-term `beta`/`SE`/`t`/`p`/95% CI, residual diagnostics),
  - `categorical_chi2` (contingency `chi^2`, `df`, `p`, Cramér's `V`, expected `< 5` warning),
  - `sql_query` (read-only `SELECT`/`WITH` query against SQLite).
- **`interpretations[]`**: Bind every conclusion to a verified `analysis_id`, separating statistical significance from practical effect magnitude and noting assumptions/non-causal limits.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/stats_engine.py build \
  --spec /app/work/stats-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Inspect `/app/output/validation.json` and `/app/output/statistical-report.md`; resolve any `--strict` error until `validation.json` reports `PASS`.

## Non-Negotiable Statistical Discipline

1. **Real Computation & Exact `N`**: Every statistic is computed directly from `/input/` rows; `reported_n` must match exact source row counts (`Concrete=1030`, `Iris=150`, `Wine=178`, etc.).
2. **Assumptions, Effect Sizes & Multiplicity**: Pair parametric and non-parametric checks, report effect sizes + 95% CIs alongside exact p-values, and apply Holm-Bonferroni correction across multiple tests.
3. **Associational & Provenance Honesty**: Never assert causal proof on observational data, relabel legacy paper cases/baselines as current snapshots, or fabricate author/organizer approvals.
4. **Edge-Case Protection**: Gracefully flag small samples (`n < 3`), zero variance, low chi-square expected counts (`< 5`), corrupt files, and block non-read-only SQLite commands.

## Deliverables Under `/app/output/`

- `result.json`, `statistical-results.csv`, `statistical-report.md`, `data-provenance-audit.json`, `stats-spec.snapshot.json`, `reproduce_stats.py`, `operations-log.json`, `validation.json`
- Standalone `verify_stats_analysis.py` (verifies deliverables and SHA-256 input immutability)

In your final reply, concisely summarize profiled datasets/SQLite tables and exact row counts, assumption checks and test selections, key effect sizes with 95% CIs and Holm-adjusted p-values, limitations, and `/app/output/` deliverables.

> **Organizer Scope Guard (challenge-95620c56)**: Original paper cases and legacy baselines are never relabeled as this new dataset version; never claim that Lin approved these new cases.
