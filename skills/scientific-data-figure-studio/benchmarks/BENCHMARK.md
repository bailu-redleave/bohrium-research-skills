# Offline Same-Input Ablation Benchmark (`scientific-data-figure-studio` v2.0.0)

> **声明**：全部数据与 SVG 均为**合成演示样例**，仅用于离线验证本 Skill 的确定性绘图与保源编辑能力，**不冒充平台正式隐藏案例或正式得分**。

## 运行命令

```bash
python3 -B benchmarks/run_ablation.py
```

## 7 组同输入对照项

1. **`A1_provenance_exact_and_no_text_to_path`**：双向溯源 `max_abs_diff == 0` 且 SVG 含真实可编辑 `<text>`。
2. **`A2_surgical_svg_edit_and_preservation_diff`**：`replace_color`、`set_text_italic`、`scale_rect_bar`、`replace_text` 精准更新目标节点，未改图层保留率 `1.0`，且 `edited_svg` 模式下仍完整生成 `element-provenance.csv`。
3. **`A3_truncated_bar_and_log_nonpositive_guard`**：拦截截断非零柱图基线与 `log10` 轴非正值。
4. **`A4_text_to_path_and_entity_typo_guard`**：拦截转曲 SVG（0 `<text>`）与缺失科学实体 `TP53`。
5. **`A5_text_overlap_and_red_green_hazard`**：拦截 SVG 重叠 `<text>` 标签与高饱和红绿并存配色。
6. **`A6_jats_xml_table_and_new_chart_types`**：原生索引 JATS XML `<table-wrap>` 数据表。
7. **`A7_executable_reproduce_figure_py`**：实际子进程运行 `reproduce_figure.py` 并验证输出 SVG SHA-256 精确一致。
