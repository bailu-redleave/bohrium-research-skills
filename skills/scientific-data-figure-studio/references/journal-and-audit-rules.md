# 期刊样式预设与六类检查点审计规则

## 1. 内置期刊样式预设（`journal_preset`）

| 预设名 | 宽度 (in) | 高度 (in) | 正文字号 (pt) | 标题字号 (pt) | 线宽 (pt) | 导出 DPI |
|---|---:|---:|---:|---:|---:|---:|
| `nature_single` | 3.5 | 2.7 | 7.5 | 8.5 | 1.1 | 300 |
| `nature_double` | 7.2 | 3.8 | 8.0 | 9.5 | 1.25 | 300 |
| `science` | 4.75 | 3.4 | 8.0 | 9.5 | 1.2 | 300 |
| `cell` | 6.8 | 4.2 | 8.5 | 10.0 | 1.3 | 300 |
| `ieee` | 3.5 | 2.6 | 8.0 | 9.0 | 1.1 | 300 |
| `default` | 6.6 | 4.2 | 9.5 | 11.0 | 1.5 | 300 |

- **色盲友好调色板（Okabe-Ito）**：`#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#E69F00`, `#56B4E9`, `#F0E442`, `#333333`。
- **可编辑矢量强制参数**：Matplotlib 始终设置 `svg.fonttype = 'none'` 与 `pdf.fonttype = 42`（TrueType 嵌入，文字不转曲）。

## 2. 六类确定性检查点（Six-Checkpoint Audit）

1. **CP1 `scientific_entities`**：核查声明的基因、蛋白、物种、化合物等科学实体是否逐字出现在 SVG `<text>` 或图注中。
2. **CP2 `spatial_relations`**：校验 SVG 合法 XML、`viewBox` 与多子图 `panel_id` 标签。
3. **CP3 `data_encoding`**：校验双向 `element-provenance.csv` 行数、`max_abs_diff == 0.0`、柱状图 `y=0` 基线（禁无故截断夸大差异）及 `log10` 轴正值约束。
4. **CP4 `legend_annotations`**：校验轴标签非空、未标注单位不得标为 `dimensionless`、误差线语义与样本量标注，及中文字符无 CJK 字体时的显式告警。
5. **CP5 `editable_source`**：解析真实落盘的 `.svg`，验证 `text_count > 0`（拦截文字被转曲成 `<path>` 的不可编辑假矢量图）。
6. **CP6 `export_format`**：校验 `.svg` 存在、`.png` 有效头与 `pHYs` 物理 DPI（`< 300` 预警）、`.pdf` `%PDF-` 魔数头；无栅格化器时诚实写入 `runtime_blocked`。
