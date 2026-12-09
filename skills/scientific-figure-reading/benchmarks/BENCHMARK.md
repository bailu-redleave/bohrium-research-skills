# Offline Same-Input Ablation Benchmark (`scientific-figure-reading` v2.0.0)

> **声明**：本目录全部测试输入均为**合成对照样本**，仅用于离线核验本 Skill 的确定性工程能力，**不冒充平台正式隐藏案例或正式评测分数**。

## 运行命令

```bash
python3 -B benchmarks/run_ablation.py
```

## 7 组同输入对照项

1. **`A1_log10_axis_calibration`**：线性误插值对数轴误差 `>1000%` vs `digitize(log10)` 精确标定（RMS `=0`）与 `±px` 误差传播。
2. **`A2_literal_table_sigfig_guard`**：拦截原表 `1.50 -> 1.5` 有效数字截断与字面漂移。
3. **`A3_5level_quote_jats_and_boundary`**：验证 `CO 2 <-> CO2` JATS 空格无损对齐并拒绝 `5.5 in 15.5` 截断误配。
4. **`A4_scope_status_unit_and_cross_para`**：验证 `organizer_supplied_scope` 完成态防误降 `partial -> answered`、未标单位误标无量纲拦截与跨段 `suggested_paragraph_id`。
5. **`A5_unit_magnitude_conflict`**：检出 `V` vs `mV` 同量纲量级冲突。
6. **`A6_spectrum_peaks_and_bar_height`**：光谱局部峰位突出度自动检测 + `bar_measurements` 柱高与误差棒跨度换算。
7. **`A7_jats_xml_table_and_fig_caption`**：原生索引出版商 JATS XML `<table-wrap>` 原表与 `<fig>` 图注。
