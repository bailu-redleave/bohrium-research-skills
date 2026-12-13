# Statistical Analysis Interpreter (`v1.3.0`)

Deterministic, zero-dependency Python 3.9+ Skill for scientific statistical analysis, hypothesis testing, assumption diagnostics, effect-size estimation, and reproducible result interpretation over CSV/TSV tables and read-only SQLite databases.

## Quick Verification

```bash
python3 tests/test_workflow.py
python3 benchmarks/run_ablation.py
```

## Entry Point

See `SKILL.md` for the 2-step `init` -> `build --strict` workflow using `scripts/stats_engine.py`.

## 本版复核

Python 标准库，可选 SciPy。配对检验假定行间独立、差值近似正态。复杂纵向设计需另建模型。

四行前后测样例保留三对，后减前的均差为 2，双侧配对检验与解析值核对一致。另跑 CSV 与 SQLite 示例并实际复算。

运行方法与最新参数以 SKILL.md 末节为准。

## 边界测试

增加 5 项边界测试。用固定种子与 SciPy 核对 132 项计算，覆盖 Welch、配对检验、精确 U、含并列的置换、Fisher 和 Pearson。

~~~bash
python3 -B -m unittest discover -s tests -p test_stress.py -v
~~~
