---
name: research-data-visualizer
description: Publication-grade research data visualization engine supporting CSV/TSV/JSON tables and read-only SQLite databases. Automates data profiling, chart-type recommendations, exact N reconciliation, journal column-width presets, Okabe-Ito colorblind-safe & BT.709 grayscale/deuteranopia accessibility audits, zero-baseline bar enforcement, explicit error bars (SD/SE/95pct CI/IQR), Welch/Holm statistical significance brackets, OLS/Spearman trendlines, multi-panel composite figures, editable SVG + vector PDF + 300-DPI PNG export, standalone captions, and plot_repro.py delivery.
license: MIT
metadata:
  version: "2.1.0"
  compatibility: "Python 3.9+ stdlib core (incl. sqlite3) with Matplotlib (optional Pillow / SciPy)"
---

# Research Data Visualizer（科研数据可视化引擎 v2.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **只读画像与图型推荐 (`init`) → 编写 `viz-spec.json` → 出版级出图、统计标注与无障碍复核 (`build`)** 两步闭环；详尽参数（`journal_preset`、`annotate_stats`、`grayscale_hatch`、`log_x`/`log_y`、`composite` 多子图与复跑校验）见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **真实数据与精确 `N` 对账**：直接从 `/input/` CSV/TSV/SQLite（只读 URI，多表必写 `table_name`）出图；`reported_n` 严格等于源表行数，禁止静默丢行或插补（全部清洗口径写入 `cleaning_rules[]`）。
2. **诚实编码、统计标注与无障碍配色**：采用 Okabe-Ito 色盲友好色板 + 差异标记/线型/可选灰度纹理（`grayscale_hatch: true`）；柱状图强制 `y=0` 基线（`truncated_baseline: false`）；显式声明 `error_bar_definition`（`sd`/`se`/`ci95`/`iqr`/`none`）；分组图优先 `show_points: true` + `annotate_stats: true`（自动 Welch t + Holm 校正显著性括号），散点图优先 `show_trendline: true`（自动标注 Pearson `r`、Spearman `ρ`、`R²`、`n`）。
3. **期刊规格可编辑导出与诚实溯源**：按目标栏宽选 `journal_preset`（`nature_single`/`nature_double`/`ieee_double` 或 `width_mm`），支持 `composite` 多面板 `(a)/(b)/(c)` 联图；锁定 `svg.fonttype='none'`、`pdf.fonttype=42`，同步输出 `.svg` + `.pdf` + 300-DPI `.png`、独立图注 `figure-captions.md`、`plot_repro.py` 与 `/app/work/*_accessibility.png`（原图|BT.709灰度|红绿色盲三联审核图）；绝不篡改数据集版本或虚构批准。

## 第 1 步：只读画像与数据驱动选图（`init`）

```bash
python3 /skills/weekly-skill/scripts/viz_engine.py init \
  --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/viz-spec.starter.json /app/work/viz-spec.json
```

阅读 `/app/work/corpus-digest.md`（含精确行数、缺失/重复行、列分布及自动生成的图型推荐与否决理由）与 `/input/case.json` `output_contract`。

## 第 2 步：编写规格、出图与视觉/无障碍复核（`build`）

在 `/app/work/viz-spec.json` 配置 `cleaning_rules[]` 与 `charts[]`（完整覆盖 `selection_rationale`、`rejected_alternatives`、`units_note`、`figure_caption`、`journal_preset`、`annotate_stats`/`show_trendline`/`show_points` 或多子图 `composite`），可选写 `/app/work/answer.md`，运行：

```bash
python3 /skills/weekly-skill/scripts/viz_engine.py build \
  --spec /app/work/viz-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
python3 /app/output/verify_data_viz.py --output-dir /app/output --input-dir /input
```

打开 `/app/output/*.png` 与 `/app/work/*_accessibility.png` 目视核查坐标刻度、零基线、统计括号、灰度/色盲可辨度与图例无遮挡；查看 `validation.json` 与 `data-provenance-audit.json` 修正问题后重跑至 `PASS`。默认非阻断收敛（退出码 `0`），最终回复简明汇报数据行数、选图与否决理由、统计标注、无障碍校验及 `/app/output/` 交付清单。
