# SUBMISSION — `experimental-plan-architect` (`v1.0.0`)

## 好任务（Problem Worth Solving）

基础 Agent 生成实验方案时常停留在“准备样品—设置对照—检测分析”的教科书式目录：变量无操作定义与单位、对照无法排除混杂、参数越出设备量程、预算与工期缺少可核算明细，风险处置只有空洞的“注意安全”，导致实验人员无法排期执行。

## 好作品（Architecture & Usage）

`experimental-plan-architect` 提供零外部依赖 Python 3.9+ 六要素约束驱动实验方案生成与优化引擎（`scripts/plan_gen_engine.py`）：

1. **`init`**：全量盘点科学文献、资源/价格/预约合同与草稿方案，记录不可变 SHA-256，生成 32 KB `corpus-digest.md`、`inputs-inventory.csv`、`plan-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性设计门禁——操作化假设与变量（含角色、定义、单位）、反推混杂因素的对照组设计（`blank`/`positive`/`negative`/`dose_gradient`/`baseline_comparator` + `confounder_ruled_out`）、设备型号与耗材规格绑定、可排期步骤表与逐项费用/工时实算核验（强制满足 `budget_cap` 与 `deadline_hours`）、有限参数定义域 `[min_allowed, max_allowed]` 与依据来源校验、拦截“注意安全”类空泛风险话术并强制要求量化止损判据与回退路径、记录版本优化差异（`revision_deltas[]`）、5 级无损原文引文锚定及反过度宣称门禁（不把前瞻规划宣称为真实实验室执行/报价/安全批件/未来实测），并自动产出 `protocol-schedule.csv`、`plan-budget-and-domains.json`、`operations-log.json` 与独立核验脚本 `verify_plan_design.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含 `verify_plan_design.py` 独立复算）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：变量缺少操作定义/单位拦截、对照缺少排除混杂说明拦截、方案超预算或算术漂移拦截、目标参数越出设备定义域拦截、空泛“注意安全”风险处置拦截、未否定真实批件/供应商报价过宣称拦截）；所有本地示例均为显式标注的合成演示数据，不冒充平台测评分数。
