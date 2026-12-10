# SUBMISSION — `experimental-plan-selector` (`v1.0.0`)

## 好任务（Problem Worth Solving）

面对多条候选实验路线时，基础 Agent 常把各方案分别描述一遍却缺少统一可比字段、只算耗材单价漏算一次性投入与排队/返工工时、未先淘汰违反硬约束的方案、或无法给出清晰的舍弃理由与权重敏感性说明。

## 好作品（Architecture & Usage）

`experimental-plan-selector` 提供零外部依赖 Python 3.9+ 对齐比较矩阵与硬约束淘汰选型引擎（`scripts/selector_engine.py`）：

1. **`init`**：全量盘点科学文献、资源/价格/预约合同与多版本候选方案，输出 32 KB `corpus-digest.md`、`inputs-inventory.csv`、`selection-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——五维统一对齐比较口径（目标匹配、资源可行、全周期成本工期、风险回退、证据强度）、权重归一化（`sum == 1.0`）与加权总分实算核验、一次性投入与按次消耗费用对账（`one_time + per_run * runs`）及全周期工时对账（制样 + 预约等待 + 执行 + 表征 + 返工缓冲）、有限参数定义域边界检查、硬约束先淘汰门禁（严禁选中违背硬约束方案；全淘汰时显式输出 `NONE_ALL_INFEASIBLE`）、每个落选方案强制具备具体 `rejection_reason`、敏感性翻转场景、5 级无损原文引文锚定及反过度宣称门禁（不把前瞻规划宣称为真实实验室执行/报价/安全批件/未来实测），并自动产出 `comparison-matrix.csv`、`decision-scorecard.json`、`operations-log.json` 与独立复核脚本 `verify_selection.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含三候选方案对比、全不可行兜底与 `verify_selection.py` 独立校验）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：权重和不等于 1 拦截、违背硬约束方案未被淘汰/被强选拦截、全周期费用/加权分算术漂移拦截、落选方案缺少舍弃理由拦截、缺失敏感性分析拦截、未否定真实报价/批件过宣称拦截）；所有本地演示数据均为显式标注的合成示例，不冒充平台测评分数。
