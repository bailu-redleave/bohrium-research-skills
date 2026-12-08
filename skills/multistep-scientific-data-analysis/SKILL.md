---
name: multistep-scientific-data-analysis
description: >-
  面向科研多步骤数据分析（CSV/TSV/JSON 与真实 SQLite 只读数据库）的五段式可复现编排引擎：原始快照与字段/缺失/重复/异常值画像、非静默清洗账本（逐步行数与分布变化）、前提自检的参数+非参数统计检验（Welch t / Mann-Whitney U / ANOVA / Kruskal-Wallis / Pearson / Spearman / 多元 OLS / 效应量 / 异常值敏感性对比 / Holm-Bonferroni 多重比较校正）、可编辑 SVG 均值±SD 组图与 {{metric_key}} 同源数字回填报告。不适用于纯文献翻译、扫描 PDF 解析或开放式网页检索。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core (incl. sqlite3); optional NumPy/SciPy/Matplotlib"
---

# 多步骤科研数据分析编排引擎（Multistep Scientific Data Analysis v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 规划 `pipeline-spec.json` 与 `report-template.md` → `run`）**，控制在 **8–14 步**内完成交付；stdout 仅吐 25–40 行高信号摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/pipeline_engine.py` 仅需 Python 3.9+ 标准库（内置只读 `sqlite3`、纯标准库多元 OLS、秩检验、Holm-Bonferroni 校正与可编辑 SVG 绘图）；若环境已装 `scipy.stats`，自动升级为精确 $p$ 值。统计口径与清洗规则见 [references/stats-and-cleaning-rules.md](./references/stats-and-cleaning-rules.md)。

---

## 第一步：原始快照、多格式/SQLite 画像与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（确认数据字典、字段语义、是否指定 SQLite 表/变体版本如 explicit source variant 与 `output_contract`），再运行：

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **原始快照与编码兼容**：计算每个数据文件 / SQLite `.db`/`.sqlite`/`.sqlite3` 的 SHA-256；CSV/TSV 按 `utf-8-sig → utf-8 → gb18030 → latin-1` 安全回退，绝不修改 `/input/` 原文件。
2. **只读 SQLite 体检**：以 `file:...?mode=ro` 只读 URI 枚举全部 `table/view`、`PRAGMA table_info`、真实总行数与精确重复行数。
3. **字段质量画像**（`/app/work/data-inventory.json` + `/app/work/case-brief.md`）：自动识别缺失标记（空串/`NA`/`NaN`/`null`/`?`）、类型混杂计数、均值/SD/中位数/IQR/偏度/超额峰度与 `1.5×IQR` 异常值计数。
4. **预填脚手架与诚实检查点**：写出 `/app/work/pipeline-spec.starter.json` 与不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：编排声明式五段流水线（`pipeline-spec.json` + `report-template.md`）

基于 `pipeline-spec.starter.json` 写出 `/app/work/pipeline-spec.json` 与含 `{{metric_key}}` 占位符的 `/app/work/report-template.md`（若题目涉及多表关联或高阶机器学习/复杂检验，可用独立 Python 脚本输出中间表与补充图表，**严禁手抄数字进报告**）。

### 六条数据分析可复现红线

1. **绝不静默丢行或改值**：所有去重（`drop_exact_duplicates` / `drop_key_duplicates`）、缺测处理（`drop_missing` / `impute_median` / `impute_mean`）、范围筛选（`filter_range`）必须写入 `cleaning_steps`，逐条落盘 `cleaning-ledger.csv`（`rows_before → rows_after, rows_affected, detail`）。
2. **异常值默认“先标记、做敏感性对比”，不武断删除**：优先用 `flag_outliers_iqr` 生成 `_is_outlier` 标记列；`group_compare` 会自动同时报告**含异常值主结果 + 剔除异常值敏感性 `sensitivity_without_outliers_p`**，判断结论是否稳健。
3. **只读 SQL 安全**：对 SQLite 写 `sql` 时仅允许 `SELECT`（引擎硬拦截 `DROP/DELETE/UPDATE/INSERT/ALTER`）；核对跨表主键行数防笛卡尔积膨胀。
4. **统计前提自检 + 参数/非参数双报 + 效应量**：每次组间比较自动检查样本量、偏度/峰度与方差比，给出 `recommended_test` 理由，并同时输出：
   - 2 组：Welch $t$（+ Cohen's $d$） & Mann-Whitney $U$（+ rank-biserial $r$）
   - $\ge 3$ 组：One-way ANOVA（+ $\eta^2$） & Kruskal-Wallis $H$
   - 相关：Pearson $r$ & Spearman $\rho$；回归：多元 OLS（截距、系数、$R^2$、adj-$R^2$、RMSE、MAE）
5. **多重比较校正**：同一分析流内全部主假设检验自动执行 **Holm-Bonferroni** 校正（`p_adj_holm`），避免 $p$-hacking。
6. **正文数字 100% 同源回填（Single Source of Truth）**：在 `/app/work/report-template.md` 中使用 `{{n_rows_raw}}`、`{{n_rows_clean}}`、`{{A1.p_primary}}`、`{{A1.p_adj_holm}}`、`{{A1.cohens_d}}`、`{{A2.r2}}` 等键，由引擎从 `metrics-registry.json` 自动回填并拦截任何未解析占位符。

---

## 第三步：一键执行、出图、回填与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/pipeline_engine.py" run \
  --spec /app/work/pipeline-spec.json \
  --report-template /app/work/report-template.md \
  --case /input/case.json --input /input \
  --work /app/work --output /app/output
```

自动输出至 `/app/output/`：`result.json`（严格适配 `output_contract` 并清除 `.checkpoint_sha`）、`cleaned_data.csv`、`cleaning-ledger.csv`、`metrics-registry.json`、`chart_<id>.svg`（含 `data-group/mean/sd/n` 属性）、`analysis-report.md`、`pipeline-spec.snapshot.json`、`validation.json`。

若 `validation.json` 提示 `unresolved_backfill_keys` 或缺失列预警，对照 `metrics-registry.json` 修正键名后重跑 `run`；最终回复直陈原始/清洗行数、关键统计量（含效应量、原始 $p$ 与 Holm 校正 $p$、异常值敏感性）、图表文件与三类边界说明。

---

## 异常处理原则

- **空表 / 列缺失 / 样本量不足 / 奇异共线矩阵 / 除零**：记录明确 `error` 与 `warnings`，继续完成其余有效分析，绝不静默填 0 伪造统计量。
- **缺 `scipy`**：自动回退纯标准库正态/Wilson-Hilferty 近似并在 `p_source` 如实标注 `stdlib_normal_approx` / `stdlib_approx`。
- **SQLite 只读失败或损坏**：记录 `uncertainties.runtime_blocked` 并输出诚实 `partial`/`input_error`。
