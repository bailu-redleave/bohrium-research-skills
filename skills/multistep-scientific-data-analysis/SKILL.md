---
name: multistep-scientific-data-analysis
description: >-
  面向科研多步骤数据分析（CSV/TSV/JSON 与真实 SQLite 只读数据库）的五段式可复现编排引擎：原始快照、全列不截断画像与 CSV-vs-SQLite 一致性核对、非静默清洗账本与 AST 安全派生列（derive_column / z-score）、前提自检（Shapiro-Wilk / Levene）的参数+非参数统计（Welch t / MWU / ANOVA / KW + 自动 Holm 校正两两事后检验、corr_matrix 共线性热图、多元 OLS 含 SE/t/p/95% CI/标准化 beta/VIF/残差诊断/5 折 CV、chi_square + Cramér's V、异常值敏感性对比、全局 Holm-Bonferroni 校正）、可编辑 SVG 组图/散点/热图（有 Matplotlib 时同步出 300 DPI PNG/PDF 预览）与 {{metric_key:.4f}} 同源数字回填报告及 reproduce_pipeline.py。不适用于纯文献翻译、扫描 PDF 解析或网页检索。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core (incl. sqlite3); optional NumPy/SciPy/Matplotlib"
---

# 多步骤科研数据分析编排引擎（Multistep Scientific Data Analysis v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 规划 `pipeline-spec.json` 与 `report-template.md` → `run`）**，控制在 **8–14 步**内完成交付；stdout 仅吐 25–40 行高信号摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/pipeline_engine.py` 仅需 **Python 3.9+ 标准库**（首行 `sys.dont_write_bytecode = True`，内置只读 `sqlite3`、纯标准库矩阵求逆多元 OLS/VIF/5 折 CV、两两事后检验、相关矩阵、$\chi^2$、Holm-Bonferroni 校正与可编辑 SVG 组图/散点/热图）；若环境已装 `scipy.stats` / `matplotlib`，自动升级为精确 $p$ 值（含 Shapiro-Wilk 与 Levene 检验）与 `300 DPI` PNG/PDF 预览（锁 `svg.fonttype='none'`、`pdf.fonttype=42`）。完整统计口径与占位符清单见 [references/stats-and-cleaning-rules.md](./references/stats-and-cleaning-rules.md)。

---

## 第一步：原始快照、全列画像、SQLite 一致性核对与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（确认数据字典、字段语义、**显式数据变体来源如 explicit source variant**、SQLite 表与 `output_contract`），再运行：

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **原始快照与编码/分隔符兼容**：计算每个 CSV/TSV/JSON 与 SQLite `.db/.sqlite/.sqlite3` 的 SHA-256；CSV 按 `utf-8-sig → utf-8 → gb18030 → latin-1` 安全回退并兼容分号分隔，绝不修改 `/input/` 原文件。
2. **只读 SQLite 体检 + CSV-vs-SQLite 一致性核对**：以 `file:...?mode=ro` 枚举全部 `table/view`、`PRAGMA table_info`、真实总行数与精确重复行索引样本；当输入同时包含 CSV 快照与 SQLite 库时，自动比对**行数、列集合、重复行数与数值列均值偏差**（`source_parity`）。
3. **全列不截断质量画像**：写出 `/app/work/data-inventory.json`、`/app/work/data-dictionary.starter.csv` 与 `/app/work/case-brief.md`（完整列出全部列，含 14+ 列高维表），记录缺失标记（空串/`NA`/`NaN`/`null`/`?`）、类型混杂、均值/SD/中位数/IQR/偏度/超额峰度与 `1.5×IQR` 异常值计数。
4. **脚手架与检查点**：写出 `/app/work/pipeline-spec.starter.json` 与不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：编排声明式五段流水线（`pipeline-spec.json` + `report-template.md`）

基于 `pipeline-spec.starter.json` 写出 `/app/work/pipeline-spec.json` 与含 `{{metric_key}}`（支持 `{{A1.r2:.4f}}` 格式串）的 `/app/work/report-template.md`。

### 七条数据分析可复现红线

1. **绝不静默丢行或改值**：所有去重（`drop_exact_duplicates` / `drop_key_duplicates`）、缺测处理（`drop_missing` / `impute_median` / `impute_mean`）、范围/类别筛选（`filter_range` / `filter_category`）、派生列（`derive_column`，如 `water / cement`、`log1p(age)`，AST 白名单零 `eval()`）与标准化（`standardize_zscore`）必须写入 `cleaning_steps`，逐条落盘 `cleaning-ledger.csv`。
2. **异常值默认“先标记、做敏感性对比”，不武断删除**：优先用 `flag_outliers_iqr` 生成 `_is_outlier` 标记列；`group_compare` 自动同时计算**含异常值主结果 + 剔除异常值 `sensitivity_without_outliers_p`**（仅在确需删除时显式加 `drop_flagged_outliers`）。
3. **只读 SQL 安全**：`primary_source` 与多条补充审计 `sql_queries` 仅允许 `SELECT`（硬拦截 `DROP/DELETE/UPDATE/INSERT/ALTER/PRAGMA =`），审计结果落盘 `sql-audit.json`；多表 `JOIN` 前先核对主键唯一性防笛卡尔积膨胀。
4. **统计前提自检 + 参数/非参数双报 + 两两事后检验**：
   - `group_compare`（2 组）：Welch $t$（Cohen's $d$）& Mann-Whitney $U$（rank-biserial $r$）+ Shapiro-Wilk / Levene；
   - `group_compare`（$\ge 3$ 组）：One-way ANOVA（$\eta^2$）& Kruskal-Wallis $H$（$\varepsilon^2$）+ **自动两两事后检验（`pairwise_posthoc` 含 Holm 校正 `p_welch_holm` / `p_mwu_holm`）**；
   - `correlation`：Pearson $r$ & Spearman $\rho$ + 自动散点回归图 `chart_<id>_scatter.svg`；
   - `corr_matrix`：全变量 Pearson/Spearman 相关矩阵、多重共线性 `|r| >= 0.85` 预警、`correlation-matrix_<id>.csv` 与可编辑热图 `chart_<id>_heatmap.svg`；
   - `ols_regression`：多元 OLS **系数 SE / $t$ / $p$ / 95% CI / 标准化 $\beta$ / VIF 共线性检验 / 残差 Durbin-Watson / 确定性 5 折交叉验证（`cv5_r2` / `cv5_rmse`）** + 预测-实测图 `chart_<id>_pred_vs_actual.svg`；
   - `chi_square`：列联表 $\chi^2$ + Cramér's $V$ + 最小期望频数 `< 5` 预警。
5. **全局多重比较校正**：同一分析流内全部主假设检验自动执行 **Holm-Bonferroni** 校正（`p_adj_holm`）。
6. **正文数字 100% 同源回填（Single Source of Truth）**：在 `report-template.md` 中使用 `{{n_rows_raw}}`、`{{n_rows_clean}}`、`{{A1.p_primary}}`、`{{A1.p_adj_holm}}`、`{{A1.eta_squared:.4f}}`、`{{A2.r2:.4f}}`、`{{A2.cv5_r2:.4f}}`、`{{A1.group.<name>.mean:.3f}}` 等键，引擎自动回填并拦截未解析占位符。
7. **明确数据口径与变体记录**：若存在重复行（如实测 25 行重复）、多尺度量纲差异或已知数据集修订版本（如 explicit Bezdek variant），在报告与 `uncertainties` 中分别说明原始口径与去重口径差异。

---

## 第三步：一键执行、出图、回填与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" run \
  --spec /app/work/pipeline-spec.json \
  --report-template /app/work/report-template.md \
  --case /input/case.json --input /input \
  --work /app/work --output /app/output
```

自动输出至 `/app/output/`：`result.json`（严格适配 `output_contract` 并清除 `.checkpoint_sha`）、`cleaned_data.csv`、`data-dictionary.csv`、`cleaning-ledger.csv`、`stats-summary.csv`、`metrics-registry.json`、`correlation-matrix_<id>.csv`（若有）、`sql-audit.json`（若有）、`chart_<id>*.svg`（+ Matplotlib 可用时的 `300 DPI` `.png`/`.pdf` 预览）、`analysis-report.md`（结构化 Markdown 表格 + 回填正文）、`pipeline-spec.snapshot.json`、**`reproduce_pipeline.py`**、`validation.json`。

若 `validation.json` 提示 `unresolved_backfill_keys` 或共线性/缺列预警，对照 `metrics-registry.json` 修正后重跑 `run`；最终回复直陈原始/清洗行数、CSV-vs-SQLite 一致性、关键统计量（效应量、原始 $p$、Holm 校正 $p$、两两事后/VIF/5 折 CV、异常值敏感性）、图表文件与三类边界说明。

---

## 异常处理原则

- **空表 / 列缺失 / 样本量不足 / 奇异共线矩阵 / 除零**：记录明确 `error` 与 `warnings`，继续完成其余有效分析，绝不静默填 `0` 伪造统计量。
- **缺 `scipy` / `matplotlib`**：自动回退纯标准库近似（`p_source` 如实标 `stdlib_normal_approx`/`stdlib_approx`）与纯标准库可编辑 SVG，绝不伪造 PNG/PDF 预览。
- **SQLite 只读失败或写语句拦截**：拦截写 SQL 并抛出明确只读异常；损坏库记入 `uncertainties.runtime_blocked` 输出诚实 `partial`/`input_error`。
