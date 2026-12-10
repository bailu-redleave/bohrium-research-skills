# Domain Rules — Scientific Analysis Code Generation & Verification

## 1. Anti-Silent-Error Taxonomy

| Silent Error Class | Failure Mechanism | Required Guardrail |
|---|---|---|
| Missing-to-zero coercion | `.fillna(0)` shifts means, variances, and regression slopes downward | Exclude missing/sentinel values (`NA`, `NaN`, `-999`, empty string) per metric or document principled imputation explicitly; never call `.fillna(0)` on measurements |
| Unaccounted duplicates | Duplicate instrument exports inflate sample size `n` and artificially shrink p-values | Report exact `rows_raw`, `rows_dropped_or_dedup`, and `rows_analyzed` satisfying `rows_raw - rows_dropped_or_dedup == rows_analyzed` |
| Unchecked parametric assumptions | Reporting `t-test`, `ANOVA`, `Pearson r`, or `OLS` p-values on skewed/heavy-tailed or heteroscedastic data | Check normality/variance/outliers (or run non-parametric Mann-Whitney / Kruskal-Wallis / Spearman) and log checks in `statistical_assumptions_checked[]` |
| Input mutation | Overwriting or appending to `/input/` destroys provenance | Strictly read-only access to `/input/`; SQLite opened with `mode=ro` + `PRAGMA query_only = ON` |
| Metric hallucination / drift | Narrative numbers diverge from actual script outputs or invent numbers after a crash | Ground every `verified_metrics[]` entry in a `returncode == 0` live execution receipt (`run_<label>.json`) |
| Nondeterminism | Unseeded sampling, tie-breaking, or hash order yields different numbers on rerun | Pin `PYTHONHASHSEED` and `ANALYSIS_SEED` and verify `max_repeat_delta <= 1e-10` across `--repeats 2` |

## 2. Exception & Degradation Handling

- **Missing optional packages**: Check `/app/work/env-snapshot.json` before importing `scipy`, `statsmodels`, `sklearn`, or `seaborn`. Fall back cleanly to installed libraries or pure Python `math`/`statistics`/`csv`/`sqlite3`, noting the fallback in `change_log[]`.
- **Corrupt, empty, or unsupported inputs**: Quarantine unreadable files in `exceptions[]` without fabricating replacement rows.
- **Honest scope attribution**: State exact dataset snapshot sizes and source variants (e.g., UCI Concrete `n=1030`, Iris `n=150` Bezdek variant, Wine `n=178`) without relabelling old baselines or claiming external approval.
