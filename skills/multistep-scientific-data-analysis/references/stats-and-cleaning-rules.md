# 清洗操作、统计检验前提与回填键参考

## 1. 支持的 `cleaning_steps` 算子（均记录于 `cleaning-ledger.csv`）
- `rename_columns`: `{"op": "rename_columns", "mapping": {"old": "new"}}`
- `drop_exact_duplicates`: `{"op": "drop_exact_duplicates"}`
- `drop_key_duplicates`: `{"op": "drop_key_duplicates", "columns": ["sample_id"]}`
- `drop_missing`: `{"op": "drop_missing", "columns": ["y", "group"]}`
- `impute_median` / `impute_mean`: `{"op": "impute_median", "columns": ["x1"]}`
- `flag_outliers_iqr`: `{"op": "flag_outliers_iqr", "columns": ["y"], "k": 1.5, "flag_col": "_is_outlier"}`（**推荐优先，非破坏性**）
- `filter_range`: `{"op": "filter_range", "column": "age", "min": 0, "max": 365}`

## 2. 统计前提自检与双报规则
- 正态性启发门槛：每组 $n \ge 30$ 或 $|\text{skew}| < 1.0$ 且 $|\text{kurt\_excess}| < 2.0$；
- 2 组默认双报 **Welch $t$**（不强假定方差齐性，附 Cohen's $d$）+ **Mann-Whitney $U$**（附 rank-biserial $r$）；
- $\ge 3$ 组默认双报 **One-way ANOVA**（附 $\eta^2$）+ **Kruskal-Wallis $H$**；
- 全部主假设检验跨 `analyses` 自动执行 **Holm-Bonferroni** 逐步校正：`p_adj_holm`；
- 若存在 `_is_outlier == True` 的行，`group_compare` 自动补算 `sensitivity_without_outliers_p`。

## 3. 同源报告回填键（`metrics-registry.json`）
在 `report-template.md` 中使用 `{{key}}`：如 `{{n_rows_raw}}`、`{{n_rows_clean}}`、`{{n_rows_removed}}`、`{{A1.p_primary}}`、`{{A1.p_adj_holm}}`、`{{A1.cohens_d}}`、`{{A1.eta_squared}}`、`{{A2.pearson_r}}`、`{{A3.r2}}`、`{{A3.rmse}}`。
