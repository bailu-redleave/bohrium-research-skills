# SUBMISSION — `constrained-param-optimizer` (`v1.0.0`)

## 好任务（Problem Worth Solving）

受约束实验参数优化任务中，通用 Agent 常提出超出仪器物理上限或文献可行域的越界参数、未把 3 个候选方案（`v1/v2/v3`）放在同一预算/工时/机时预约口径下精确核算，或通过删减必要对照组来强行压低成本，甚至把纸面规划方案误称为已实测结果或已获伦理安全批件。

## 好作品（Architecture & Usage）

`constrained-param-optimizer` 提供零外部依赖 Python 3.9+ 实验参数约束优化与多版本方案核算引擎（`scripts/plan_gen_engine.py`），在严格有限参数可行域（`[min_allowed, max_allowed]`）、前瞻性资源/价格/机时预约合同约束下完成 `v1/v2/v3` 候选方案对比（`candidate-plans-comparison.csv`）、分项预算与工时精确闭合核验、混杂因素对照绑定、量化止损回退预案、5 级无损原文引文锚定与前瞻场景诚实边界防夸大门禁，并输出独立核验脚本 `verify_plan_design.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`）与 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`，拦截参数越出可行域、预算/工时算术不平或超上限、空洞止损预案、伪造原文引文及将纸面优化方案宣称为实测实验室结果/正式安全批准），本地演示均为合成夹具。
