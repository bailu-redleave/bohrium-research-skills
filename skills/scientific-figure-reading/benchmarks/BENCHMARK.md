# Offline Ablation Benchmark（合成对照基准说明）

运行 [run_ablation.py](./run_ablation.py) 对 **5 组基础 Agent 高发失败模式** 执行同输入 Before/After 量化实测（全部使用人工合成样本，不代表官方隐藏案例分数）：

1. **A1 — 对数轴（`log10`）标定 vs 线性误插值**
2. **A2 — 显微比例尺换算与 `±px` 误差传播**
3. **A3 — `organizer_supplied_scope` 完成态防误降级（`answered` vs 误标 `partial`）**
4. **A4 — 原表字面有效数字保真（拦截 `1.50 -> 1.5` 与数值篡改）**
5. **A5 — 5 级无损引文对齐（JATS 空格兼容 + `5.5 in 15.5` 双重数字边界防截断 + 错段提示）**

```bash
python3 -B benchmarks/run_ablation.py
```
