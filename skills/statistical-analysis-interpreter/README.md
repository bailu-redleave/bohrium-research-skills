# Statistical Analysis Interpreter (`v3.1.0`)

Deterministic, zero-dependency Python 3.9+ Skill for scientific statistical analysis, hypothesis testing, full assumption & sensitivity diagnostics, OLS heteroscedasticity/normality checks, statistical-vs-practical significance interpretation, editable SVG diagnostic plots, and reproducible result delivery over CSV/TSV tables and read-only SQLite databases.

## Key Capabilities (`v3.1.0`)

- **CSV-vs-SQLite Parity Audit**: Row/column/shared-column multiset reconciliation (handles extra SQLite primary-key `id` columns cleanly) + read-only SQLite queries (`mode=ro`).
- **Full Parametric + Non-Parametric + Post-Hoc + Sensitivity Suite**: Welch $t$, exact Mann-Whitney U ($N \le 64$ DP with ties) + Bootstrap 95% CI, One-Way/Welch ANOVA, Kruskal-Wallis + Holm pairwise post-hoc, Pearson/exact Spearman + Bootstrap 95% CI, paired $t$, 2×2 exact Fisher / $\chi^2$, and IQR outlier sensitivity reruns.
- **OLS Regression Diagnostics**: Standardized $\beta$, VIF, Durbin-Watson, **Koenker studentized Breusch-Pagan heteroscedasticity test**, and **residual Shapiro-Wilk / Jarque-Bera normality diagnostics**.
- **Statistical vs. Practical Significance & Visual Diagnostics**: Structured Holm $p$ vs. effect-size alignment table (Section 2b) + pure-stdlib editable SVG plots (`diag_*_groups.svg`, `diag_*_scatter.svg`, `diag_*_residuals.svg`).
- **Independent Verification**: Both `verify_stats_analysis.py --output-dir ... --input-dir ...` and `reproduce_stats.py <input> <fresh_dir>` verify deliverables and exact numeric replay.

## Quick Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
python3 -B benchmarks/scipy_check.py /tmp/stats_bench
python3 -B benchmarks/crosscheck_extended.py /tmp/stats_bench
```

## Entry Point

See [SKILL.md](SKILL.md) for the 2-step `init` -> `build --strict` workflow using `scripts/stats_engine.py`.
