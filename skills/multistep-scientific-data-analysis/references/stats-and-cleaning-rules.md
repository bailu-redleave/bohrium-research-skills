# 统计口径、清洗算子与 `{{metric_key}}` 回填参考手册（v2.0.0）

## 1. 清洗与特征派生算子（`cleaning_steps`）

| `op` | 关键参数 | 行为与账本记录 |
|---|---|---|
| `rename_columns` | `mapping: {old: new}` | 统一列名，记录改名数 |
| `drop_exact_duplicates` | — | 按全列精确去重，记录删除行数 |
| `drop_key_duplicates` | `columns: [...]` | 按主键去重（保留首次出现） |
| `drop_missing` | `columns: [...]`（空则全列） | 剔除含 `"" / NA / N/A / NaN / null / none / ? / -- / .` 的行 |
| `impute_median` / `impute_mean` | `columns: [...]` | 用非缺失中位数/均值填补，账本记录实际填补值 |
| `flag_outliers_iqr` | `columns: [...]`, `k: 1.5`, `flag_col: "_is_outlier"` | **默认推荐**：非破坏性标记 Tukey 围栏外样本供敏感性对比 |
| `drop_flagged_outliers` | `flag_col: "_is_outlier"` | 显式删除已标记异常值（仅在确有必要时使用） |
| `filter_range` | `column`, `min`, `max` | 保留 `[min, max]` 内有效数值行 |
| `filter_category` | `column`, `include: [...]`, `exclude: [...]` | 按类别白/黑名单筛选 |
| `derive_column` | `column`, `expr` | AST 白名单行级计算（支持 `+-*/^`, `sqrt/log/ln/log10/log1p/exp/abs/min/max`，零 `eval()`），如 `water / cement` |
| `standardize_zscore` | `columns: [...]` | 非破坏新增 `<col>_z` 标准化列（不覆盖原列） |

## 2. 统计分析类型与前提判定（`analyses`）

| `type` | 必填字段 | 输出指标与前提检测 |
|---|---|---|
| `describe` | `columns`（可选） | `n, mean, sd, sem, min, q1, median, q3, max, iqr, skew, kurt_excess, iqr_outliers` |
| `group_compare`（2 组） | `group_col`, `value_col` | **双报** Welch $t$（Cohen's $d$）+ Mann-Whitney $U$（rank-biserial $r$）；Shapiro-Wilk（有 SciPy 时）+ Levene 方差齐性 + 异常值敏感性 `sensitivity_without_outliers_p` |
| `group_compare`（$\ge 3$ 组） | `group_col`, `value_col` | **双报** One-way ANOVA（$\eta^2$）+ Kruskal-Wallis $H$（$\varepsilon^2$）+ **自动两两事后检验**（`3 <= k <= 10`，Holm 校正 `p_welch_holm` & `p_mwu_holm`）+ 异常值敏感性 |
| `correlation` | `x_col`, `y_col` | Pearson $r$ & Spearman $\rho$ + 散点回归 SVG |
| `corr_matrix` | `columns`（可选）, `collinearity_threshold`（默认 `0.85`） | 全对 Pearson/Spearman 相关、`p_adj_holm`、高共线性预警、CSV 矩阵与 SVG 热图 |
| `ols_regression` | `y_col`, `x_cols` | 截距、系数、**SE / $t$ / $p$ / 95% CI / 标准化 $\beta$ / VIF 共线性（`>=10` 预警）**、$R^2$、adj-$R^2$、RMSE、MAE、残差偏度/峰度/Durbin-Watson、**确定性 5 折交叉验证（`cv5_r2`/`cv5_rmse`/`cv5_mae`）** + 预测-实测 SVG |
| `chi_square` | `col_a`, `col_b` | 列联表 $\chi^2$、df、$p$、Cramér's $V$、最小期望频数（`< 5` 提示改用 Fisher 精确检验） |

- **正态性推荐口径**：各组 $n \ge 30$，或偏度 `|skew| < 1` 且超额峰度 `|kurt_excess| < 2`（若装有 SciPy 且组 $n < 30$，同时要求 Shapiro-Wilk $p \ge 0.05$）时推荐参数检验，否则推荐非参数检验；**无论推荐哪项，参数与非参数结果均同时输出**。
- **多重比较校正**：同一 `run` 中全部主假设检验的 `p_primary` 统一做 Holm-Bonferroni 步降校正（`p_adj_holm`）。

## 3. 常用 `{{metric_key}}` 回填键（支持 `{{key:.4f}}` 安全格式串）

- 全局：`{{n_rows_raw}}`、`{{n_rows_clean}}`、`{{n_rows_removed}}`、`{{n_cols}}`、`{{n_outliers_flagged}}`
- `describe`：`{{A1.<col>.mean}}`、`{{A1.<col>.sd}}`、`{{A1.<col>.median}}`、`{{A1.<col>.iqr}}`、`{{A1.<col>.n}}`
- `group_compare`：`{{A1.p_primary}}`、`{{A1.p_adj_holm}}`、`{{A1.p_welch}}`、`{{A1.p_mwu}}`、`{{A1.cohens_d}}`、`{{A1.p_anova}}`、`{{A1.p_kruskal}}`（别名 `p_kw`）、`{{A1.eta_squared}}`、`{{A1.epsilon_squared}}`、`{{A1.sensitivity_without_outliers_p}}`、`{{A1.group.<safe_name>.mean}}`
- `correlation`：`{{A2.pearson_r}}`、`{{A2.p_pearson}}`、`{{A2.spearman_rho}}`、`{{A2.p_spearman}}`、`{{A2.n}}`
- `corr_matrix`：`{{A3.n_collinear_pairs}}`、`{{A3.max_abs_r}}`
- `ols_regression`：`{{A4.r2}}`、`{{A4.adj_r2}}`、`{{A4.rmse}}`、`{{A4.mae}}`、`{{A4.cv5_r2}}`、`{{A4.cv5_rmse}}`、`{{A4.coef.<safe_feat>}}`、`{{A4.vif.<safe_feat>}}`
- `chi_square`：`{{A5.chi2}}`、`{{A5.p_chi2}}`、`{{A5.cramers_v}}`

## 4. 只读 SQLite 安全策略

- 强制 `sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)`。
- 硬拦截 `DROP / DELETE / UPDATE / INSERT / ALTER / REPLACE / TRUNCATE / ATTACH / DETACH / CREATE / VACUUM / PRAGMA <k> =`。
- 如需保留跨源核对或分组聚合查询，可写入 `spec.sql_queries: [{"id": "Q1", "file": "data.sqlite", "sql": "SELECT ..."}]`，结果自动归档至 `sql-audit.json`。
