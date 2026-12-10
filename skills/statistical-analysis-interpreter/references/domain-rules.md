# Domain Rules — Statistical Analysis & Result Interpretation

1. **Exact Sample Reconciliation**: Always reconcile `reported_n` against raw `/input/` row counts (e.g., UCI Concrete `N=1030`, Iris Bezdek variant `N=150`, Wine `N=178`) and separately report exact duplicates or excluded missing cases.
2. **Parametric vs Non-Parametric Pairing**: Check skewness, excess kurtosis, Jarque-Bera p-value, and group variance ratios before interpreting parametric tests; pair Welch's `t`/ANOVA/Pearson with Mann-Whitney `U`/Kruskal-Wallis/Spearman.
3. **Effect Sizes & Multiplicity**: Never report p-values in isolation. Pair exact p-values with effect sizes (Hedges' `g`, rank-biserial `r`, `eta^2`, `omega^2`, `r`, `R^2`, Cramér's `V`), 95% confidence intervals, and Holm-Bonferroni adjustment across multiple tests.
4. **Causal & Provenance Discipline**: Observational snapshots establish statistical association, not causality. Never relabel legacy paper cases/old baselines as current dataset versions or claim unauthorized approvals.
5. **Edge Cases**: Explicitly handle small samples (`n < 3`), zero variance, expected chi-square cell counts `< 5`, and read-only SQLite constraints (`SELECT`/`WITH` only).
