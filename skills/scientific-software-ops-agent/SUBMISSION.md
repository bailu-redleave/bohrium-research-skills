# SUBMISSION — `scientific-software-ops-agent` (`v1.0.0`)

## 好任务

本 Skill 面向 `agent-d1ab67e5`（科研软件操作 Agent），聚焦在真实 LibreOffice 环境中完成归属明确的 UCI 科研数据集导入、参数与单位配置、公式重算、PDF 导出、重开复核以及终止态/失败检测/回滚恢复/幂等性断言。严禁模拟软件或仅凭写入态冒充重算成功。

## 好作品

零依赖 Python 3.9+ 标准库引擎 `scripts/software_ops_engine.py`（配合 `scripts/core_guardrails.py`）：
1. `init`：盘点 UCI 数据集与 SHA-256、探测 `soffice`/`pdftoppm` 路径并写入诚实 `partial` 检查点。
2. `build-ods`：纯标准库生成含 `Data`/`Summary`/`Config` 三表与标准 OpenFormula（`COUNT`/`AVERAGE`/`MIN`/`MAX`）的真实 `.ods`，在 Harbor 中调用无头 `soffice` 执行真实重算与 PDF 导出并重开 XML 校验计算值。
3. `build --strict`：执行 9 项硬门禁并生成 `result.json`、`software-ops-report.md`、`param-config.csv`、`operation-trace.json`、`validation.json` 与 `verify_software_ops.py`。

## 好效果

1. 端到端单测（`tests/test_workflow.py`）：完整验证 CSV 导入、8 个 OpenFormula 单元格生成、护栏校验与独立复核脚本通过。
2. 6 探针护栏消融（`benchmarks/run_ablation.py`）：`6/6` 拦截模拟软件、缺失重算、未重开校验、缺失 UCI 归属、缺失幂等断言与伪造重算文本；洁净对照通过。
3. 14 项预检全部通过，零 `.pyc` 泄漏。
