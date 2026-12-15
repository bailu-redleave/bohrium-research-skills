# Reviewer Guide（5 分钟离线复核手册）

本手册用于快速核验 `multistep-scientific-data-analysis` **v3.1.1** 的纯离线自包含性、只读 SQLite 安全防护、非安全单步容错、非静默清洗账本、完整统计与回归诊断、可编辑图表与字节级可复现同源回填能力。

## 1. CLI 冒烟与只读目录防呆（~10 秒）

```bash
python3 scripts/pipeline_engine.py --help
python3 scripts/pipeline_engine.py init --help
python3 scripts/pipeline_engine.py run --help
```

- 全部返回 `exit 0`（兼容 Python 3.9–3.14，`argparse` 无裸 `%`）；入口首行设 `sys.dont_write_bytecode = True`，不加 `-B` 也不写入 `__pycache__` / `.pyc`。

## 2. 全量离线回归、压力与容错单元测试（~20 秒）

```bash
python3 -B -m unittest discover -s tests -v
```

覆盖 4 个测试套（30+ 项独立测试，`0 skipped`）：
1. `test_workflow.py`：CLI `--help`/零 `.pyc`、只读 SQLite 审计与写库硬拦截、CSV-vs-SQLite 一致性、3 组 ANOVA/KW + Holm 事后 + 异常敏感性、AST 安全派生 + OLS/VIF/5 折 CV、`corr_matrix`/`chi_square`、`minimal-demo` 与 `reproduce_pipeline.py` 复跑及消融基准；
2. `test_stress.py`：`left_join` 多边界压力、残缺/重复/冲突键、错拼字段、常量列与极小样本；
3. `test_v24_pipeline.py` / `test_v3_pipeline.py`：精确 Mann-Whitney U、精确 Fisher/Spearman、确定性重放与宽表热图；
4. `test_v31_resilience.py`：4 步开箱 `starter`、`partial_warning` 单步非阻断容错、模糊列名匹配、多表 `source_file`、Koenker Breusch-Pagan 与残差 Shapiro-Wilk、`summary_figure.png`、SQLite-only 跳过主键 `id`、中文/BOM/分号表及无 SciPy/Matplotlib 纯标准库降级。

## 3. 同输入离线消融基准（~5 秒，合成样本，非正式评测案例）

```bash
python3 -B benchmarks/run_ablation.py
```

## 4. 最小合成示例体验（~10 秒）

见 [examples/minimal-demo/README.md](examples/minimal-demo/README.md)（内含 `sample-case.json` 与 `sample-data.csv`，明示为合成演示样本）。

## 5. 安全与边界核查

- **只读数据库（硬安全护栏）**：所有 `sqlite3.connect` 强制 `file:...?mode=ro` URI + 正则硬拦截 `DROP/DELETE/UPDATE/INSERT/ALTER/REPLACE/TRUNCATE/ATTACH/DETACH/CREATE/VACUUM/PRAGMA =`；路径穿越（`..` 或越出 `/input/`）硬拦截。
- **非安全边缘异常（非阻断容错）**：列名微差、空分组、常量列、奇异矩阵或失配联表均单步降级为 `partial_warning` 并继续跑完主线。
- **零 `eval()`**：`derive_column` 采用 AST 节点白名单且幂次硬限 `|p| <= 50`。
- **可选依赖诚实降级**：缺 `scipy` 时在 `p_source` 标明 `stdlib_normal_approx` / `stdlib_approx`；缺 `matplotlib` 时仅输出纯标准库可编辑 SVG，不伪造 PNG/PDF。
