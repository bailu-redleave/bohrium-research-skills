# multistep-scientific-data-analysis

面向 **Bohrium Skill Arena（多步骤数据分析 Agent，`agent-6aefb2fd`）** 的零外部依赖五段式可复现数据分析 Skill。

## 核心能力
- **`init`**：多编码 CSV/TSV/JSON 与只读 **SQLite**（`mode=ro` URI）自动画像（SHA-256、总行数、精确重复行数、缺失计数、偏度/超额峰度、`1.5×IQR` 异常计数），生成 `data-inventory.json`、`case-brief.md`、`pipeline-spec.starter.json` 与早期 `partial` 检查点。
- **`run`**：
  1. 原始读取 / 只读 `SELECT` SQL（硬拦截写操作）；
  2. 非静默清洗账本 `cleaning-ledger.csv`（`drop_exact_duplicates` / `drop_key_duplicates` / `drop_missing` / `impute_median` / `impute_mean` / `flag_outliers_iqr` / `filter_range` / `rename_columns`）；
  3. 前提自检 + 参数/非参数双报（Welch $t$ + Cohen's $d$、Mann-Whitney $U$ + rank-biserial、One-way ANOVA + $\eta^2$、Kruskal-Wallis $H$、Pearson $r$ / Spearman $\rho$、多元 OLS）+ 自动异常值敏感性复算 + **Holm-Bonferroni** 多重比较校正；
  4. 可编辑矢量 `chart_<id>.svg`（含 `data-group/mean/sd/n` 属性）；
  5. `{{metric_key}}` 同源数字回填报告 `analysis-report.md` 与严格 `output_contract` 封装 `result.json`。

## 快速验证
```bash
python3 -B scripts/pipeline_engine.py --help
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
