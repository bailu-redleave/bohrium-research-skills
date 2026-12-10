# Submission Summary — `statistical-analysis-interpreter` (`v1.0.0`)

- **Target Challenge**: `challenge-c0e1e220` — 统计分析与结果解读 (Statistical Analysis & Result Interpretation)
- **Architecture**: Zero-dependency Python 3.9+ stdlib statistical computation & guardrail engine (`scripts/stats_engine.py`, `scripts/core_guardrails.py`), with automatic `scipy.stats` acceleration when present and pure-stdlib exact continued-fraction special functions (`betainc`, `gammaincc`, `erfc`) as fallback.
- **Core Capabilities**:
  1. Native CSV/TSV/JSON and read-only SQLite (`mode=ro`) profiling with exact row counts, duplicate counts, missingness %, IQR outlier counts, skewness/kurtosis normality diagnostics, and zero-variance flags.
  2. Deterministic execution of `descriptive`, `two_group_comparison` (Welch `t` + Hedges' `g`/Cohen's `d` + 95% CI & Mann-Whitney `U` + rank-biserial `r`), `multi_group_comparison` (one-way ANOVA + `eta^2`/`omega^2` & Kruskal-Wallis + `epsilon^2`), `correlation` (Pearson `r` + Fisher-z 95% CI & Spearman `rho`), `ols_regression` (`R^2`, adj-`R^2`, `F`, RMSE, per-term `beta`/`SE`/`t`/`p`/95% CI), `categorical_chi2` (`chi^2`, Cramér's `V`, expected `< 5` alert), and read-only `sql_query`.
  3. Automatic Holm-Bonferroni multiple-testing correction across all inferential tests in a case.
  4. Strict guardrails: exact `reported_n` reconciliation, explicit cleaning-rule enforcement, causal-overclaim detection on observational datasets, dataset-provenance anti-relabeling & anti-fabricated-approval guard, and read-only SQLite enforcement.
- **Verification**:
  - End-to-end unit tests (`tests/test_workflow.py`) covering CSV + dynamically generated SQLite databases, all 7 statistical executors, Holm adjustment, and guardrail rejection tests.
  - 6-probe deterministic ablation harness (`benchmarks/run_ablation.py`) achieving `6/6` (100% guardrail catch rate vs 0% baseline).
  - Clean-room 14-gate preflight verified (`preflight_skill.py`).
