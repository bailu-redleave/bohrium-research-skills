# Scientific Data Figure Studio (`scientific-data-figure-studio` v2.0.0)

面向可投稿科研数据图表的生成与保源编辑 Skill（纯 Python 3.9+ 标准库底座，自动联动 Matplotlib / CairoSVG / rsvg-convert / Inkscape），强制保持可编辑矢量文字（`svg.fonttype='none'`、`pdf.fonttype=42`）、双向源数据溯源与六类确定性检查点审计。

## 核心特性

1. **9 类出版级图型**：`bar`、`grouped_bar`、`horizontal_bar`、`stacked_bar`、`line`、`scatter`、`boxplot`、`violin`、`heatmap`，支持柱顶数值标注（`show_value_labels`）与出版级**显著性括号连接线**（`x1, x2, y, text`）。
2. **多源数据画像（`init`）**：扫描 CSV/TSV/JSON 与 **JATS XML `<table-wrap>`**，输出 SHA-256、均值/SD/极值、非正值对数安全预警、已有 SVG 图层/文本/配色体检与 CJK 字体探测。
3. **无损外科手术式 SVG 编辑（`edit-svg`）**：保留 `svg/xlink/dc/cc/rdf` 命名空间，支持 `replace_text`、`set_attr`、`update_style`、`replace_color`、`set_text_italic`、`scale_rect_bar`、`add_text`、`remove_by_id`；`build` 自动合并变更日志并计算 **`svg_preservation_diff`**。
4. **双模式双向溯源**：`chart_spec` 与 `edited_svg` 均导出 `element-provenance.csv`（`element_id ↔ source_file:row:col:literal:plotted_value:abs_diff`）。
5. **六类确定性审计（CP1–CP6）**：科学实体拼写、空间布局与 SVG 文本碰撞预警、数据编码（`max_abs_diff == 0` / `y=0` 基线 / 对数轴正值）、图例单位（`未标单位 != 无量纲`）+ CJK + 红绿色盲预警、可编辑 `<text>`（拦转曲）+ 图层保留 Diff、`300 DPI` PNG `pHYs` 与 `%PDF-` 校验。
6. **真实可执行 `reproduce_figure.py`**：一键重跑 `chart-spec.snapshot.json` 并比对输出 SVG SHA-256。

## 目录结构

| 路径 | 用途 |
|---|---|
| [SKILL.md](SKILL.md) | Agent 调用剧本（`init -> [edit-svg] -> build`） |
| [SUBMISSION.md](SUBMISSION.md) | 提交自述（好任务 / 好作品 / 好效果） |
| [REVIEWER_GUIDE.md](REVIEWER_GUIDE.md) | 5 分钟离线复核手册 |
| [scripts/chart_engine.py](scripts/chart_engine.py) | 绘图、SVG 保源编辑与六类检查点主引擎 |
| [scripts/core_guardrails.py](scripts/core_guardrails.py) | 通用 Harbor 护栏与严格合同校验 |
| [references/journal-and-audit-rules.md](references/journal-and-audit-rules.md) | 期刊预设、Okabe-Ito 配色、编辑算子与 CP1–CP6 规范 |
| [assets/svg-edit-template.json](assets/svg-edit-template.json) | `edit-svg` 操作清单模板 |
| [examples/minimal-demo/](examples/minimal-demo/README.md) | 可直接运行的合成 CSV 演示（非正式评测案例） |
| [benchmarks/run_ablation.py](benchmarks/run_ablation.py) | 7 组离线同输入消融基准 |
| [tests/test_workflow.py](tests/test_workflow.py) | 8 项离线回归单测 |

## 快速开始

```bash
python3 -B scripts/chart_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/fig_work --output /tmp/fig_out

python3 -B scripts/chart_engine.py build \
  --spec examples/minimal-demo/sample-spec.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/fig_work --output /tmp/fig_out
```

## 依赖与许可

- **必需**：Python 3.9+ 标准库。
- **可选**：`matplotlib`（推荐，出 SVG/PDF/300 DPI PNG）、`cairosvg` / `rsvg-convert` / `inkscape`（用于已有 SVG 栅格化预览）。
- **许可**：MIT License（见 [LICENSE.txt](LICENSE.txt)）。
