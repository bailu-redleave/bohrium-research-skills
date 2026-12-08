# Offline Ablation Benchmark（合成对照基准说明）

运行 [run_ablation.py](./run_ablation.py) 对 **5 组科研绘图高发痛点** 执行同输入 Before/After 实测（合成样本，非正式评测案例）：
1. **A1** — 可编辑 SVG `<text>` 节点 vs 文字转曲 `<path>` 拦截
2. **A2** — 图元↔源数据行列双向溯源（`element-provenance.csv`, `max_abs_diff == 0.0`）
3. **A3** — 外科手术式保源 SVG 编辑（保留未改动图层 `<g>` 与元素 ID + `change-log.json`）
4. **A4** — 截断柱图基线（`y_zero_baseline: false`）、科学实体拼写缺失与未标注单位误标 `dimensionless` 拦截
5. **A5** — 对数轴（`log10`）非正值数据预警
