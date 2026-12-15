---
name: multistep-scientific-data-analysis
description: Reproducible 5-stage scientific data analysis orchestrator for CSV/TSV/JSON tables and read-only SQLite databases. Performs immutable input snapshotting, full-column profiling, CSV-vs-SQLite parity auditing, non-blocking cleaning & join ledgers with fuzzy column recovery, assumption-checked parametric/non-parametric statistics (Welch t, exact DP Mann-Whitney U, Welch/one-way ANOVA, Kruskal-Wallis + Holm post-hoc, exact 2x2 Fisher, OLS with SE/CI/VIF/Breusch-Pagan/Shapiro/5-fold CV, correlation heatmaps), editable SVG/300-DPI PNG charts, single-source {{metric_key}} report backfill, and reproduce_pipeline.py delivery.
license: MIT
metadata:
  version: "3.1.1"
  compatibility: "Python 3.9+ stdlib core (incl. sqlite3); optional NumPy/SciPy/Matplotlib/Pillow"
---

# 多步骤科研数据分析编排引擎（Multistep Scientific Data Analysis v3.1.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 命令闭环（`init` 全列画像并预填 4 步开箱骨架 → 按需微调 `pipeline-spec.json` 与 `report-template.md` → `run` 非阻断执行、出图、同源回填与终验）**；详尽联表基数、精确秩检验、事后校正与占位符速查见 [references/stats-and-cleaning-rules.md](./references/stats-and-cleaning-rules.md)。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

## 第 1 步：只读快照、全列画像与 4 步开箱骨架预填（`init`）

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：登记 `/input/` SHA-256、只读 URI 核验 SQLite 实际可读表并计算 `source_parity`（含 `row_multiset_match` 逐行哈希对账）、全列不截断输出 `/app/work/case-brief.md` 与 `data-inventory.json`、生成**开箱即用的 4 步 `pipeline-spec.starter.json`**（仅对已核验存在的 SQLite 表附只读 `SQL1..3`、自动选定目标列 `flag_outliers_iqr`、预填 `A1` 描述统计 / `A2` 组间对比或相关 / `A3` 相关性热图 / `A4` OLS 多元回归，多表输入自动附带次表 `source_file` 分析）、精确占位符模板 `report-template.starter.md` 及早期 `partial` 检查点（含 `.checkpoint_sha`）。

## 第 2 步：按需定制声明式流水线与同源回填模板
可直接复用或微调 `pipeline-spec.starter.json` → `/app/work/pipeline-spec.json` 与 `report-template.starter.md` → `/app/work/report-template.md`（用 `{{metric_key}}` / `{{A4.r2:.4f}}` 同源回填），严格遵守 6 条红线：
1. **非阻断容错 + 安全硬拦截**：写操作 SQL（`DROP`/`DELETE`/`UPDATE`/`INSERT`/`ALTER`）与目录越界路径硬报错拦截；其余列名微差、空分组、可选键缺失、重复标记列或未知步骤自动执行模糊列名匹配或单步 `status: "partial_warning"` 软跳过并记录告警，绝不让单步边缘异常中断整条流水线。
2. **非静默清洗与异常值先标后敏**：`cleaning_steps` 逐条写入 `cleaning-ledger.csv`（含每步 `status` 与行数前后对比）；默认 `flag_outliers_iqr` 非破坏标列并由 `group_compare` 自动计算全样本 vs 去异常值敏感性并输出 `sensitivity-summary.csv`。
3. **只读 SQL 核验与多表编排**：`sql_queries` 执行只读核验并自动写入 `sql-audit.json` 与 `metrics-registry.json`（如 `{{SQL1.total_rows}}`）；单次 `run` 支持在 `analyses[]` 项上指定可选 `"source_file"` 跨多表联合分析（如 Concrete / Iris / Wine）。
4. **参数/非参数双报 + 残差诊断 + Holm 多重校正**：
   - `group_compare`：2 组报 Welch $t$（Cohen's $d$）+ 精确动态规划 Mann-Whitney $U$（$n\le 64$ 含并列精确计数）+ rank-biserial $r$；$\ge 3$ 组报 Welch/One-way ANOVA + Kruskal-Wallis + Holm 校正两两事后检验；
   - `correlation` / `corr_matrix`：Pearson $r$ & Spearman $\rho$（$n\le 8$ 精确排列）+ 共线性预警与最多 16 列全标注热图；
   - `ols_regression`：SE/$t$/$p$/95% CI/标准化 $\beta$/VIF/Durbin-Watson/**Breusch-Pagan 异方差检验**/残差 Shapiro 正态性/5 折 CV；
   - `chi_square`：2×2 低期望自动切换双侧 Fisher 并附 Cramér's $V$；全部主检验统一 Holm-Bonferroni 校正。
5. **出版级矢量/300-DPI 联图与单源回填**：默认输出可编辑 SVG。安装 Matplotlib 和 Pillow 后另存 300-DPI PNG/PDF，并自动拼合 `/app/output/summary_figure.png` 与 `/app/work/pipeline_charts_overview.png`；正文数字 100% 从 `metrics-registry.json` 回填。
6. **5 阶段检查点与契约自适配**：落盘 `stage-checkpoints.json` 与 `result.json`（自动适配 `output_contract.required_fields`、`pipeline_steps`、`sqlite_audit_queries`、`metrics_reconciled` 与 `uncertainty`），缺依赖或局部降级如实披露，绝不伪造指标。

## 第 3 步：一键执行、回填与终验（`run`）

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" run \
  --spec /app/work/pipeline-spec.json --report-template /app/work/report-template.md \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

检查 `validation.json`（确认 `valid == true`、`scorecard.unresolved_backfill_keys == 0` 且无 `[required_files]` 缺失告警）。逐项核对 `output_contract.required_files`，若合同要求额外自定义文件直接补齐至 `/app/output/` 即可（默认非阻断收敛不死锁）。按任务和可用依赖核对 `/app/output/` 产物（`result.json`、`cleaned_data.csv`、`cleaning-ledger.csv`、`stats-summary.csv`、`sensitivity-summary.csv`、`metrics-registry.json`、`analysis-report.md`、`summary_figure.png`、`chart_*.svg/.png`、`reproduce_pipeline.py`）；最终回复简明总结样本量变化、CSV-vs-SQLite 对账、核心效应量/原始与校正 $p$ 值、敏感性与异方差诊断及边界限制。
