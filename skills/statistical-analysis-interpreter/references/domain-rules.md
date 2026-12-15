# 科研统计分析口径、前提诊断、敏感性与精确检验细则（v3.1.0）

## 1. 按列缺失码与主检验配置示例
```json
{
  "analysis_id": "A1",
  "source_rel": "data.csv",
  "analysis_type": "two_group_comparison",
  "group_col": "arm",
  "group_a": "NA",
  "group_b": "B",
  "y_col": "mass",
  "primary_test": "welch_t",
  "missing_tokens_by_column": {"arm": [], "mass": ["NA", -999]},
  "units": {"mass": "mg"}
}
```
`units` 仅记录单位不做换算；`missing_tokens_by_column` 可对每列单独覆盖全局缺失标记；`categorical_chi2` 兼容 `x_col`/`y_col` 与 `row_col`/`col_col` 键名。`init` 阶段自动跳过自增主键列（如 `id`/`sample_id`）并执行 CSV-vs-SQLite 一致性核对（含 `shared_columns_multiset_match` 与多余主键列标注）。

## 2. 各检验精确算法、前提诊断与解释边界
- **两组独立比较（`two_group_comparison`）**：报 `group_a - group_b`。`primary_test` 取 `welch_t`（均值差 + Hedges' $g$/Cohen's $d$ + 95% CI）或 `mann_whitney_u`（秩次排序 + rank-biserial $r$ + 确定性 Bootstrap 95% 中位数差 CI）。合并样本 $N \le 64$ 时使用整数双倍平均秩动态规划精确双侧检验（保留并列），更大样本使用并列校正正态近似；同步报告 **IQR 异常值剔除敏感性重跑**（`sensitivity_without_iqr_outliers`）。
- **配对比较（`paired_t`）**：仅用于每行对应同一独立对象的前后测（`x_col` 前测、`y_col` 后测，关 `deduplicate_exact`），报后减前均差、95% CI、Cohen's $d_z$ 与剔除配对数；长表须先按对象唯一键配齐。
- **多组比较（`multi_group_comparison`）**：按预设问题选 `welch_anova`、`one_way_anova`（$\eta^2$/$\omega^2$）或 `kruskal_wallis`（$\varepsilon^2$），并自动输出 **Holm-Bonferroni 校正两两事后检验**与 IQR 敏感性分析；某组仅 0 或 1 条有效观测时保留频数并暂停多组推断；中位数中心 Levene 仅描述离散度差异，不证明方差相等。
- **相关性（`correlation`）**：指定 `pearson`（Fisher-$z$ 95% CI）或 `spearman`（$\le 8$ 完整配对含并列精确排列检验，大样本 $t$ 近似 + 确定性 Bootstrap 95% CI），附 IQR 敏感性检验。
- **列联表（`categorical_chi2`）**：2×2 表总量 `< 40` 或任一期望频数 `< 5` 时 `auto` 选用双侧 Fisher 精确检验（保留 Pearson 对比及 Cramér's $V$）。
- **多元回归（`ols_regression`）**：内部中心化/标准化保证数值精度并返回原单位系数、SE、$t$、$p$、95% CI、标准化 $\beta$、VIF、Durbin-Watson、**Koenker 学生化 Breusch-Pagan 异方差检验**及 **残差 Shapiro-Wilk / Jarque-Bera 正态性诊断**；常量响应、奇异矩阵或完全拟合时不报告推断 $p$ 值。
- **统计显著 vs 科学实际意义**：在 `statistical-report.md` Section 2b 与 `result.json` 中强制对照 Holm 校正 $p$ 值（Markdown 正文对极小下溢 `0.0` 记作 `<1e-15`，JSON 保留精确浮点）与标准化效应量级（Cohen's $d$/$r$/$\eta^2$/$R^2$/$V$），警惕大样本微小效应陷阱。
- **轻量可编辑诊断图**：纯标准库输出 `diag_*_groups.svg`、`diag_*_scatter.svg`、`diag_*_residuals.svg`（全部经过 XML 转义）。
- **复跑与独立核验**：
  - `python3 -B /app/output/verify_stats_analysis.py --output-dir /app/output --input-dir /input`
  - `python3 -B /app/output/reproduce_stats.py /input /app/work/recheck`（末项须为全新目录）
  - 离线 SciPy 对照：`python3 -B benchmarks/scipy_check.py /app/work`（132 项）与 `benchmarks/crosscheck_extended.py /app/work`（216 项）。
