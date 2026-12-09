# SUBMISSION — 科研数据图表生成与保源编辑引擎（`scientific-data-figure-studio` v2.0.0）

## 1. 好任务

科研数据图表交付的核心不是“画得好看的位图”，而是 **source-bound 可复核矢量工程**：每个图元（柱高、点位、热图格、误差线）必须精确对应源数据行列，物种/基因/化合物名零拼错且符合斜体规范，编辑已有 SVG 时必须**保留未改图层与 ID**，导出件必须保持**可编辑文字（严禁转曲为 `<path>`）**、符合期刊 DPI/配色规范，并附可独立重跑的复现脚本。

## 2. 好作品

- **纯 Python 3.9+ 标准库底座 + 可选 Matplotlib / CairoSVG / rsvg-convert / Inkscape**（[scripts/chart_engine.py](scripts/chart_engine.py)）：
  - **9 类出版级图型**：`bar`、`grouped_bar`、`horizontal_bar`、`stacked_bar`、`line`、`scatter`、`boxplot`（兼容 Matplotlib 3.9+ `tick_labels`）、`violin`、`heatmap`（色盲友好 `viridis` + 格内标值 + colorbar），支持柱顶数值标注与出版级**显著性括号连接线**（`x1, x2, y, text`）；
  - **多源表摄入**：支持 CSV/TSV/JSON 及 **JATS XML `<table-wrap>`** 原生提取与画像；
  - **真·保源 SVG 外科手术编辑器（`edit-svg`）**：完整保留 `svg/xlink/dc/cc/rdf` 命名空间，支持 `replace_text`、`set_attr`、`update_style`、`replace_color`（一键切 Okabe-Ito）、`set_text_italic`（物种/基因斜体）、`scale_rect_bar`（按新源值等比缩放柱高并写 `data-source-value`）、`add_text` 与 `remove_by_id`；`build` 自动合并变更日志并计算 **`svg_preservation_diff`**（量化未改动 `<g id>` 图层保留率）；
  - **双模式双向溯源**：无论 `chart_spec` 新建还是 `edited_svg` 保源改图，均输出 `element-provenance.csv`（`element_id ↔ source_file:row:col:literal:plotted_value:abs_diff`）；
  - **六类确定性检查点（CP1–CP6）**：CP1 科学实体逐字核验 · CP2 空间布局与 **SVG 水平 `<text>` 碰撞预警** · CP3 数据编码（`max_abs_diff == 0`、柱图 `y=0` 基线、对数轴正值） · CP4 轴标签/单位（`未标单位 != 无量纲`）+ CJK 字体 + **红绿色盲并存预警** · CP5 可编辑 `<text>`（拦转曲）+ `svg_preservation_diff` · CP6 `300 DPI` PNG `pHYs` 物理分辨率与 `%PDF-` 头校验；
  - **真实可执行复现脚本**：自动导出可运行的 `reproduce_figure.py`（调用 `chart_engine.py build` 并比对输出 SVG SHA-256）。

## 3. 好效果

离线同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（全合成数据与 SVG，非正式评测案例）实跑 **7/7 PASS**：
- `A1_provenance_exact_and_no_text_to_path`：验证双向溯源 `max_abs_diff == 0` 且 SVG 含真实可编辑 `<text>`（`svg.fonttype='none'`）；
- `A2_surgical_svg_edit_and_preservation_diff`：验证 `replace_text` / `replace_color` / `set_text_italic` / `scale_rect_bar` 精准改动目标节点且未改图层 100% 保留（`layer_retention_rate == 1.0`），`edited_svg` 模式下仍产出 `element-provenance.csv`；
- `A3_truncated_bar_and_log_nonpositive_guard`：拦截截断非零柱图基线与 `log10` 轴非正值；
- `A4_text_to_path_and_entity_typo_guard`：拦截 0 个 `<text>` 的转曲 SVG 及拼错的物种/基因实体；
- `A5_text_overlap_and_red_green_hazard`：拦截重叠 `<text>` 标签与高饱和红绿并存配色；
- `A6_jats_xml_table_and_new_chart_types`：验证 JATS XML `<table-wrap>` 提取及 `heatmap` / `horizontal_bar` / `stacked_bar` / `violin` + 显著性括号渲染；
- `A7_executable_reproduce_figure_py`：实际子进程运行 `reproduce_figure.py` 复现 SVG 并通过 SHA-256 校验。
