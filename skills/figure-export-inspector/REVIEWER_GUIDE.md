# Reviewer Guide — 5 分钟离线复核手册（`figure-export-inspector` v2.0.0）

## 1. 一键运行单测与 8 项消融探针
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
python3 -B export_artwork.py --help
```
预期：16 项单测全部 `OK`（`skipped=0`），消融探针 `8/8 PASS`，零 `__pycache__`。

## 2. 关键检查点
1. **真实文件回读**：检查 `examples/` 导出后生成的 `preflight.json`，确认每项均有 `required`、`measured`、`pass` 与 `all_pass`。
2. **反作弊门禁**：低原生分辨率 `imshow`、大小写不匹配的 `required_text`（`12 mW` vs `12 MW`）、路径穿越与冲突规格均被准确拦截。
3. **诚实降级**：缺失 Ghostscript 时 EPS 报告 `readable: null` 与明确诊断，不虚报渲染通过。
