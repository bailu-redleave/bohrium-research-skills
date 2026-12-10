# SUBMISSION — `experimental-feasibility-auditor` (`v1.0.0`)

## 好任务（Problem Worth Solving）

实验方案纸面路线常常看似通顺，但决定能否开工的关键是七类刚性约束（假设与变量、对照组、设备材料、时间成本、参数范围、风险异常、伦理与安全）。现有 Agent 容易把“方案未写明”默许为“已满足”、凭感觉估算总费用与排期、漏查有限参数边界或给出空泛的“建议进一步确认”。

## 好作品（Architecture & Usage）

`experimental-feasibility-auditor` 提供零外部依赖 Python 3.9+ 两步可行性审查与真实算术校验引擎（`scripts/feasibility_engine.py`）：

1. **`init`**：全量盘点科学文献、资源/价格/预约合同与多版本候选方案，计算不可变 SHA-256，生成 32 KB `corpus-digest.md`、`resource-inventory.csv`、`feasibility-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——强制覆盖七类约束、严禁将 `fail` 或 `missing_in_plan_not_assumed_met` 误判为无条件 `feasible`、四态资源分级（`available_in_house`/`outsourceable`/`procurement_required`/`unavailable`）、逐项费用 `qty * unit_cost` 与工时累加的真实算术及预算/工期上限校验、有限参数定义域 `[min_allowed, max_allowed]` 边界校验、对非 `feasible` 结论强制要求可执行 `conditions_to_proceed[]`、5 级无损原文引文锚定、不可读文件隔离及反过度宣称门禁（不把前瞻规划情景宣称为真实实验室执行、真实供应商报价、正式伦理/安全批件或未来实测响应），并自动产出 `feasibility-matrix.csv`、`resource-cost-schedule.json`、`operations-log.json` 与独立校验脚本 `verify_feasibility.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含 3 个版本候选方案对比与 `verify_feasibility.py` 独立复算）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：漏审七类约束拦截、将方案缺失项误标为无条件可行拦截、费用算术漂移拦截、超参数定义域边界拦截、条件可行缺少可执行条件拦截、未否定真实批件/供应商报价过宣称拦截），所有本地示例均明确标注为合成演示数据，不冒充平台正式测评分数。
