# scientific-data-figure-studio

面向 **Bohrium Skill Arena（科研数据图表生成与编辑，`challenge-1bd90d8a`）** 的可编辑矢量科研绘图与保源编辑 Skill。

## 核心能力
- **`init`**：自动剖析 CSV/TSV/JSON 数据表（均值/SD/缺失/非正值/SHA-256）、纯标准库 XML 体检已有 `.svg`（图层/可编辑 `<text>`/图元/`viewBox`）、探测 `matplotlib`/`cairosvg`/`rsvg-convert` 及系统 CJK 字体，写入 `case-brief.md`、`chart-spec.starter.json` 与早期 `partial` 检查点。
- **`edit-svg`**：纯标准库 XML 外科手术式保源编辑（`replace_text` / `set_attr` / `update_style` / `add_text` / `remove_by_id`），完整保留未改动图层/样式/ID 并生成逐项 `change-log.json`。
- **`build`**：
  - 优先使用 Matplotlib 输出 **`svg.fonttype='none'` 可编辑 SVG + `pdf.fonttype=42` 矢量 PDF + `300 DPI` PNG**（内置 Nature/Science/Cell/IEEE 预设与 Okabe-Ito 色盲友好调色板）；
  - 无 Matplotlib 时自动回退 **纯标准库分层 SVG 1.1 渲染器**（每图元附 `data-source-file` / `data-source-row` / `data-value` 属性）；
  - 产出双向溯源表 `element-provenance.csv`、`reproduce_figure.py`、`chart-spec.snapshot.json`、`figure-delivery-report.md`、`validation.json` 与严格适配 `output_contract` 的 `result.json`；
  - 执行 **六类确定性检查点审计**（科学实体、空间关系、数据编码/柱图 `y=0` 基线、图例标注与单位、可编辑源文件、导出格式与 PNG `pHYs` DPI）。

## 快速验证
```bash
python3 -B scripts/chart_engine.py --help
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## 依赖
- **必需**：Python 3.9+ 标准库（纯离线）。
- **可选**：`matplotlib`（同时产出可编辑 SVG/PDF/300 DPI PNG）、`cairosvg` 或 `rsvg-convert`（SVG 栅格化预览）；缺失时优雅降级并诚实记录 `runtime_blocked`。
