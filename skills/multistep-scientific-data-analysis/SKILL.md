---
name: multistep-scientific-data-analysis
description: Reproducible 5-stage scientific data analysis orchestrator for CSV/TSV/JSON tables and read-only SQLite databases. Performs immutable input snapshotting, full-column profiling, CSV-vs-SQLite parity auditing, non-silent cleaning & join ledgers with AST-safe derived columns, assumption-checked parametric/non-parametric statistics (Welch t, exact DP Mann-Whitney U, Welch/one-way ANOVA, Kruskal-Wallis + Holm post-hoc, exact 2x2 Fisher, OLS with SE/CI/VIF/5-fold CV, correlation heatmaps), editable SVG/300-DPI PNG charts, single-source {{metric_key}} report backfill, and reproduce_pipeline.py delivery.
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ stdlib core (incl. sqlite3); optional NumPy/SciPy/Matplotlib/Pillow"
---

# 多步骤科研数据分析编排引擎（Multistep Scientific Data Analysis v3.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 命令闭环（`init` 全列画像 → 编写 `pipeline-spec.json` 与 `report-template.md` → `run` 执行、出图、同源回填与终验）**；详尽联表基数、精确秩检验、事后校正与占位符速查见 [references/stats-and-cleaning-rules.md](./references/stats-and-cleaning-rules.md)。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

## 第 1 步：只读快照、全列画像与 CSV-vs-SQLite 核对（`init`）

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：登记 `/input/` SHA-256、只读 URI 体检 SQLite 全部表并计算 `source_parity`（含 `row_multiset_match` 逐行哈希比对）、全列不截断输出 `/app/work/case-brief.md`（含针对当前数据的 5 阶段分析蓝图）与 `data-inventory.json`、生成预填 `pipeline-spec.starter.json`、同源回填模板 `report-template.starter.md` 及早期 `partial` 检查点（含 `.checkpoint_sha`）。

## 第 2 步：编排声明式流水线与同源回填模板
基于 `pipeline-spec.starter.json` 编写 `/app/work/pipeline-spec.json` 与 `/app/work/report-template.md`（用 `{{metric_key}}` / `{{A1.r2:.4f}}` 同源回填，杜绝手抄漂移），严格遵守 6 条红线：
1. **非静默清洗与联表基数守卫**：全部去重（`drop_exact_duplicates` / `drop_key_duplicates` 须给完整键，残缺键保留）、缺测、筛选、`left_join`（默认 `many_to_one` 拦截右表重复键与未授权失配）、AST 白名单 `derive_column` 及 `standardize_zscore`（派生/标记列必用新列名）写入 `cleaning_steps` 并记入 `cleaning-ledger.csv`。
2. **异常值先标后敏**：默认 `flag_outliers_iqr` 标列并由 `group_compare` 同步计算含/去异常值敏感性对比（`sensitivity_without_outliers_p`），不武断删行。
3. **只读 SQL 自动预填与指标入库**：`init` 自动为 SQLite 数据库预填只读行数校验 `sql_queries`，`run` 硬拦截写操作并输出 `sql-audit.json` 且把查询结果自动注册进 `metrics-registry.json`（如 `{{SQL1.total_rows}}`）。
4. **先定口径再检验，参数/非参数双报 + 敏感性台账 + 多重校正**：
   - `group_compare`：按 `group_order[0] - group_order[1]` 报方向；2 组报 Welch $t$（Cohen's $d$）+ 精确动态规划 Mann-Whitney $U$（合计 $n\le 64$ 含并列精确计数，超限并列校正正态近似）+ rank-biserial $r$；$\ge 3$ 组报 Welch/One-way ANOVA + Kruskal-Wallis + Holm 校正两两事后检验；并自动落盘 `sensitivity-summary.csv`（全样本 vs 去 IQR 异常值稳健性对比）；
   - `correlation` / `corr_matrix`：Pearson $r$ & Spearman $\rho$（$n\le 8$ 精确排列）+ 共线性预警与最多 16 列全标注相关性热图；
   - `ols_regression`：SE/$t$/$p$/95% CI/标准化 $\beta$/VIF/Durbin-Watson/5 折 CV（完美拟合不报残差检验）；
   - `chi_square`：2×2 期望频数 $<5$ 自动以双侧 Fisher 为主检验并附 Cramér's $V$；全部主检验统一 Holm-Bonferroni 校正。
5. **出版级矢量/300-DPI 联图与单源回填**：组间对比（含个体点叠加与精确 `n=`）、散点回归（含 95% CI 阴影带）、16 列热图与 OLS 预测对比图全部同步输出 `svg.fonttype='none'` SVG + 300-DPI PNG/PDF，多图自动拼合 `/app/output/summary_figure.png` 与 `/app/work/pipeline_charts_overview.png`；正文数字 100% 从 `metrics-registry.json` 回填（未传模板时自动回落完整报告）。
6. **5 阶段检查点与诚实降级**：全程落盘 `stage-checkpoints.json`（1 导入对账 → 2 清洗台账 → 3 统计校正 → 4 出版成图 → 5 同源回填），缺依赖/样本不足/奇异矩阵/多口径差异如实写入 `uncertainties`，绝不静默伪造指标。

## 第 3 步：一键执行、回填与终验（`run`）

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" run \
  --spec /app/work/pipeline-spec.json --report-template /app/work/report-template.md \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

检查 `validation.json`（拦截 `unresolved_backfill_keys` 与口径告警）并核对 `/app/output/` 全部产物（`result.json`、`cleaned_data.csv`、`cleaning-ledger.csv`、`stats-summary.csv`、`metrics-registry.json`、`analysis-report.md`、`chart_*.svg/.png`、`reproduce_pipeline.py`）；最终回复简明总结样本量变化、一致性核对、核心效应量/原始与校正 $p$ 值、敏感性结果与边界限制。
