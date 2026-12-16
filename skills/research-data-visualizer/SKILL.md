---
name: research-data-visualizer
description: Publication-grade research data visualization engine supporting CSV/TSV/JSON tables and read-only SQLite databases. Automates data profiling, exact N reconciliation, chart-type justification, Okabe-Ito colorblind-safe & grayscale-readable styling, zero-baseline bar enforcement, explicit error-bar definitions (SD/SE/95pct CI/IQR), overlap-free tick wrapping/rotation, editable SVG + vector PDF + 300-DPI PNG export, standalone captions, and reproducible plot_repro.py delivery.
license: MIT
metadata:
  version: "3.3.0"
  compatibility: "Python 3.9+ stdlib core (incl. sqlite3) with Matplotlib (optional Pillow / SciPy)"
---

# Research Data Visualizer（科研数据可视化引擎 v3.3）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 步闭环（`init` 画像 → 编写 `viz-spec.json` → `build` 出图与核验）**；详尽参数见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **真实数据与精确 `N` 对账**：直接从 `/input/` CSV/TSV/SQLite（只读 URI，多表必写 `table_name`）绘图；`reported_n` 严格等于实际源表行数，严禁静默丢行或插补（全部清洗策略写入 `cleaning_rules[]`）。
2. **诚实编码、统计标注与无障碍配色**：采用 Okabe-Ito 色盲友好配色 + 差异线型/标记/填充纹；柱状图强制 `y=0` 基线（`truncated_baseline: false`）；显式声明 `error_bar_definition`（`sd`/`se`/`ci95`/`iqr`/`none`，支持柱状图误差棒与折线图阴影误差带，`n=1` 不画误差区间）；折线图支持数值/ISO 日期轴与可选 `log_x`/`log_y`，存在重复 `x` 时须声明 `"replicates": "mean"` 或 `"median"`；支持 `scatter`（自动 OLS + 95% CI 阴影带 + 智能避让 `r/ρ/R²/p` 角注）、`box`/`violin`（支持 `show_points: true` 与不交叉 Kruskal-Wallis + Holm 显著性括号）、双因子分组 `bar_with_error`/`box`（自动数值序排列）、最多 18 列 WCAG 反色 `heatmap_corr` 与带中位数标注的 `histogram`。
3. **可编辑出版导出与量化无障碍核验**：锁定 `svg.fonttype='none'`、`pdf.fonttype=42`，同步输出 `.svg` + `.pdf` + 300-DPI `.png`、300-DPI 均衡拼版 `figure_composite.png`、全图型 `figure_data_summary.csv`（含热图）、`accessibility-audit.json`（及四联灰度/色盲预览 `/app/work/accessibility_audit.png`）、独立图注 `figure-captions.md` 与 `plot_repro.py`；绝不篡改数据集版本或虚构批准。

## 第 1 步：只读画像与表结构核对（`init`）

```bash
python3 /skills/weekly-skill/scripts/viz_engine.py init \
  --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/viz-spec.starter.json /app/work/viz-spec.json
```

阅读 `/app/work/corpus-digest.md`（32 KB）与 `/app/work/data-profile.json`，核实每张表与 SQLite 表名、精确行数、缺失/重复行、数值分布、分类水平及 `/input/case.json` `output_contract`。

## 第 2 步：编写可视化规格并渲染出版级图包（`build`）

在 `/app/work/viz-spec.json` 配置 `cleaning_rules[]`、`charts[]`（含 `chart_type`、`source_rel`、`table_name`、`x_col`/`y_col`/`group_col`、`reported_n`、`error_bar_definition`、`truncated_baseline: false`、`colorblind_safe_palette: true`、`selection_rationale`、`rejected_alternatives`、`figure_caption` 及 `contract_fields`），可选写 `/app/work/answer.md`，运行：

```bash
python3 /skills/weekly-skill/scripts/viz_engine.py build \
  --spec /app/work/viz-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
python3 /app/output/verify_data_viz.py --output-dir /app/output --input-dir /input
```

打开生成的 `/app/output/*.png` 与 `/app/output/figure_composite.png` 目视复核坐标标签、图例、缺口断点、零基线与无文字重叠；若 `build` 输出 `BUILD NEEDS_FIX`（默认非阻断退出码 `0`，全部有效图件已先行落盘），按打印的 `[FIX]` 条目修订 `viz-spec.json` 并重跑至 `BUILD PASS`（最多 2 轮）。最终回复简明汇报数据行数、选图理由、无障碍/基线核验与 `/app/output/` 交付清单。
