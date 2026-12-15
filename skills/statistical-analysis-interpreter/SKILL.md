---
name: statistical-analysis-interpreter
description: Reproducible, assumption-checked statistical analysis engine for CSV, TSV, JSON and read-only SQLite scientific datasets. Supports CSV-vs-SQLite shared-column multiset parity, per-column missing-value codes, descriptive stats, Welch t / exact DP Mann-Whitney U (n<=64 with ties) + bootstrap median-diff CI, paired_t, Welch & one-way ANOVA, Kruskal-Wallis + Holm post-hoc, exact small-sample Spearman + bootstrap CI & 2x2 Fisher, OLS with SE/CI/std_beta/VIF/Durbin-Watson/Shapiro-Wilk/Breusch-Pagan heteroscedasticity diagnostics, IQR outlier sensitivity, statistical vs practical significance contrast, lightweight SVG diagnostic plots, and independent reproduce_stats.py delivery.
license: MIT
metadata:
  version: "3.1.0"
  compatibility: "Python 3.9+ stdlib core (incl. sqlite3); optional NumPy/SciPy"
---

# Statistical Analysis Interpreter（科研统计分析与结果解读引擎 v3.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 步闭环（`init` 画像并预填多表 starter → 先定统计口径并微调 `stats-spec.json` → `build` 执行、诊断出图与解读）**；详尽按列缺失码、配对检验、精确动态规划秩检验与复跑规范见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **先定口径与主检验，绝不看 $p$ 值选检验**：先明确研究设计（`observational_dataset` 等）、独立观测单位、配对依据、比较方向（`group_a - group_b`）、主检验与多重检验族；多表 SQLite 必写 `table_name`，CSV 重名列/错宽行会自动停机核查。
2. **精确 `N` 对账与按列缺失码**：所有统计量直接从 `/input/` 计算，`reported_n` 严格等于源表行数；当不同列复用同一编码（如 `NA` 为有效组名、`-999` 为数值缺失）时，必用 `missing_tokens_by_column` 按列配置。
3. **假设核查、残差异方差、敏感性、诊断图与「统计显著 vs 科学实际意义」对照**：
   - 同时输出参数与非参数结果（两组附确定性 Bootstrap 中位数差 95% CI、相关性附 Bootstrap Spearman $\rho$ 95% CI、多组自动附 Holm 校正两两 Welch $t$/MWU 事后检验）；
   - OLS 自动输出标准化 $\beta$、VIF 共线性、Durbin-Watson、**残差正态性（Shapiro-Wilk / Jarque-Bera）与 Koenker Breusch-Pagan 异方差检验**；
   - 自动完成 CSV-vs-SQLite 共享列逐行哈希对账、IQR 异常值敏感性对照（`statistical-assumptions-and-sensitivity.csv`）、轻量矢量诊断图（`diag_*.svg`）及**统计显著（Holm $p$）与效应量实际意义分级对照表**；观测数据绝不作因果定论，单观测组（$n\le 1$）、零方差或奇异回归不强报推断 $p$ 值。

## 第 1 步：只读数据画像、跨库对账与多表 Starter（`init`）

```bash
python3 /skills/weekly-skill/scripts/stats_engine.py init \
  --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/stats-spec.starter.json /app/work/stats-spec.json
```

阅读 `/app/work/corpus-digest.md`（32 KB）与 `/app/work/data-profile.json`，核对精确行数、CSV-vs-SQLite 逐行对账、SQLite 表清单、重复行、缺测率、偏度/峰度、IQR 异常值及 `/input/case.json` `output_contract`。

## 第 2 步：编写分析规格并执行确定性统计（`build`）
在 `/app/work/stats-spec.json` 填写 `study_design`、`cleaning_rules[]`、唯一 `analysis_id` 的 `analyses[]`（支持 `descriptive`、`two_group_comparison`、`paired_t`、`multi_group_comparison`、`correlation`、`ols_regression`、`categorical_chi2`、`sql_query`）、绑定 `analysis_id` 的 `interpretations[]` 与 `contract_fields`，可选写 `/app/work/answer.md`，运行：

```bash
python3 /skills/weekly-skill/scripts/stats_engine.py build \
  --spec /app/work/stats-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
python3 /app/output/verify_stats_analysis.py --output-dir /app/output --input-dir /input
```

核查 `/app/output/validation.json`（确认 `passed == true` 且无缺失的 `output_contract.required_files`）、`statistics.snapshot.json` 与 `statistical-report.md`，修正告警后重跑至 `PASS`。默认非阻断收敛（退出码 `0`），最终回复简明汇报数据行数、CSV-vs-SQLite 对账、假设与 Breusch-Pagan/残差正态性诊断、效应量/95% CI/原始与 Holm 校正 $p$ 值、统计显著 vs 科学实际意义判读、非因果边界与 `/app/output/` 清单。
