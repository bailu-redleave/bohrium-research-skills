# SUBMISSION — `scientific-code-runner` (`v1.0.0`)

## 好任务（Problem Worth Solving）

科研数据分析代码中最危险的失败不是语法报错，而是“脚本顺利跑完却算出静默错误”：将缺失值静默填 0 导致均值失真、未核对精确重复行即做分组统计、未检查正态性/方差齐性直接报告参数检验 p 值、对原始数据目录就地写回破坏原始快照、或未锁定环境版本与随机种子导致隔日复跑数字漂移。

## 好作品（Architecture & Usage）

`scientific-code-runner` 提供零外部依赖 Python 3.9+ 三步闭环引擎（`scripts/code_engine.py`）：

1. **`init`**：记录真实 `env-snapshot.json`（Python/OS/科学计算包版本），以严格只读方式（`sqlite3` `mode=ro` + `PRAGMA query_only=ON`）剖析全部 CSV/TSV/SQLite 与数据字典，计算不可变 SHA-256，生成 32 KB `corpus-digest.md`、`data-schema.md`、`code-spec.starter.json`，并早落盘 `partial` 检查点。
2. **`run`**：在隔离只读子进程中固定 `--seed` 重复执行分析脚本（默认 `--repeats 2`），记录完整命令行参数、退出码、耗时、`stdout`/`stderr`、解析出的关键数值指标及复跑一致性（`max_repeat_delta`）到 `/app/work/runs/run_<label>.json`。
3. **`build`**：执行 9 项确定性反静默错误门禁（输入目录 SHA-256 不可变校验、真实运行回执校验、重复运行确定性校验、Python AST 反 `.fillna(0)` / 禁止写入 `/input/` / 禁止硬编码个人路径审查、参数检验前提披露校验、声明指标与真实运行输出对账、行数守恒 `rows_raw - rows_dropped_or_dedup == rows_analyzed`、不可读文件隔离诚实度及反过度宣称门禁），并自动产出 `analysis_scripts/*.py`、`operations-log.json`、`run-receipts.json` 及可独立一键复跑脚本 `reproduce_analysis.py`。

## 好效果（Verification & Ablation Evidence）

本地确定性端到端单元测试（`tests/test_workflow.py`）和 6 组反静默错误对照消融探针（`benchmarks/run_ablation.py`）全部可复跑验证，覆盖 `.fillna(0)` 拦截、`/input/` 只读保护（精确区分读与写）、未披露假设的参数检验拦截、指标漂移拦截、行数核算偏差拦截、缺失回执拦截以及临时真实 SQLite 只读查询与 `reproduce_analysis.py --rerun` 独立复现（所有本地演示数据均明确标注为合成/示例，不冒充平台正式测评分数）。
