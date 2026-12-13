# Research Data Visualizer (`research-data-visualizer`)

Python 3.9+ workflow with Matplotlib for publication exports and SciPy for t intervals for profiling CSV/TSV/SQLite scientific datasets and generating reproducible, colorblind-safe editable SVG, PDF, and 300-DPI PNG publication figures with standalone captions and provenance audits.

## Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## 本版复核

Matplotlib，t 区间需要 SciPy。外部透传图须另附完整绘图代码，复杂图不能用简化图替代。

两组各四点，重读 SVG 确认保留两个组标，合计绘制八点。另测试 CSV 与 SQLite 绘图输出。

运行方法与最新参数以 SKILL.md 末节为准。

## 边界测试

新增重复横坐标、错误分组列、逐对有效样本量、单样本误差和 t 区间测试。

~~~bash
python3 -B -m unittest discover -s tests -p test_stress.py -v
~~~
