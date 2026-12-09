# 期刊样式预设、保源编辑算子与六类检查点参考手册（v2.0.0）

## 1. 期刊尺寸与排版预设（`journal_preset`）

| 预设名 | 宽度 (in) | 高度 (in) | 正文字号 (pt) | 标题字号 (pt) | 线宽 (pt) | DPI |
|---|---:|---:|---:|---:|---:|---:|
| `nature_single` | 3.50 | 2.70 | 7.5 | 8.5 | 1.10 | 300 |
| `nature_double` | 7.20 | 3.80 | 8.0 | 9.5 | 1.25 | 300 |
| `science` | 4.75 | 3.40 | 8.0 | 9.5 | 1.20 | 300 |
| `cell` | 6.80 | 4.20 | 8.5 | 10.0 | 1.30 | 300 |
| `ieee` | 3.50 | 2.60 | 8.0 | 9.0 | 1.10 | 300 |
| `default` | 6.60 | 4.20 | 9.5 | 11.0 | 1.50 | 300 |

- **色盲友好调色板（Okabe-Ito）**：`#0072B2`（蓝）、`#D55E00`（朱红）、`#009E73`（青绿）、`#CC79A7`（紫红）、`#E69F00`（橙黄）、`#56B4E9`（天蓝）、`#F0E442`（黄）、`#333333`（炭灰）。
- **矢量可编辑硬参数**：Matplotlib 强制 `svg.fonttype = 'none'`、`pdf.fonttype = 42`、`ps.fonttype = 42`、`axes.unicode_minus = False`。

## 2. 支持的 9 类图型（`panel.chart_type`）

- `bar` / `grouped_bar`：垂直柱状/分组柱状（默认 `y_zero_baseline: true`，可选 `show_value_labels: true`）；
- `horizontal_bar`：水平柱状图（适合长类别名）；
- `stacked_bar`：堆叠柱状图；
- `line`：折线图（支持 `err_col` 误差线）；
- `scatter`：散点图（支持 `err_col` 误差棒）；
- `boxplot`：箱线图（自动兼容 Matplotlib `tick_labels=` / `labels=`）；
- `violin`：小提琴图（含中位数与极值）；
- `heatmap`：热图（`z_matrix` 或 `series` 行矩阵，默认色盲友好 `viridis`，`annotate_cells: true`）。
- **显著性标注**：点标注 `{"x": 1, "y": 14.5, "text": "*"}` 或 **括号连接线** `{"x1": 0, "x2": 1, "y": 15.2, "h": 0.4, "text": "** p=0.004"}`。

## 3. 外科手术式 SVG 保源编辑算子（`edit-svg`）

| `action` | 参数 | 用途 |
|---|---|---|
| `replace_text` | `id`（可选）, `old`（可选）, `new` | 精准替换标签/标题/数值文字 |
| `set_attr` | `id`, `attr`, `value` | 更新任意 XML 属性（保留其余属性） |
| `update_style` | `id`, `style: {k: v}` | 原地合并 CSS `style` 属性 |
| `replace_color` | `old_color`, `new_color` | 全图将非友好配色（如纯红/纯绿）替换为 Okabe-Ito |
| `set_text_italic` | `id` 或 `match` | 为物种名/基因名（如 *E. coli*, *TP53*）添加 `font-style="italic"` |
| `scale_rect_bar` | `id`, `baseline_y`, `old_value`, `new_value` | 按新源数据值等比更新柱形 `height`/`y` 并写 `data-source-value` |
| `add_text` | `parent_id`（可选）, `new_id`, `x`, `y`, `text`, `font_size`, `fill` | 在指定图层新增可编辑 `<text>` |
| `remove_by_id` | `id` | 删除冗余元素 |

## 4. 六类确定性检查点（CP1–CP6）

1. **CP1 科学实体**：`scientific_entities` 须逐字出现在 SVG `<text>` 或 `caption` 中。
2. **CP2 空间布局**：SVG XML 合法、具 `viewBox`，且水平 `<text>` 估算边界无 `IoA > 35%` 碰撞。
3. **CP3 数据编码**：`element-provenance.csv` 核验 `max_abs_diff <= 1e-9`；柱图禁无故截断 `y=0`；`log10` 轴禁 `<= 0` 点。
4. **CP4 图例与单位**：拦截 `y_unit_status == "unlabeled_not_dimensionless"` 却填 `"dimensionless"`；拦截缺失/占位 `y_label`；检测 CJK 字体缺失与高饱和红绿并存配色。
5. **CP5 可编辑源文件**：SVG 必须含 `text_count > 0`（拦转曲）；若提供 `original_svg_path`，输出 `svg_preservation_diff` 图层保留率。
6. **CP6 导出格式**：校验 PNG `pHYs` 物理分辨率（`< 295 DPI` 预警）与 `%PDF-` 魔数头。
