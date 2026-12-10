# SUBMISSION — `research-proposal-architect` (`v1.0.0`)

## 好任务（Problem Worth Solving）

撰写开题报告与研究计划书时，基础 Agent 常将研究背景写成泛泛文献罗列而非“已知—未知—待验证”缺口，导致研究问题、考核目标、技术路线、阶段计划、风险备选与预期成果彼此脱节；同时极易忽略周期与经费约束，给出“加强管理/视情况调整”式空话风险预案，或混用夸张口号与未核实的前期/伦理前提。

## 好作品（Architecture & Usage）

`research-proposal-architect` 提供零外部依赖 Python 3.9+ 七要素开题报告生成与可行性校验引擎（`scripts/proposal_engine.py`）：

1. **`init`**：全量盘点 `/input/` 课题指南、前期数据与参考文献，输出 32 KB `corpus-digest.md`、`inputs-inventory.csv`、预填 `proposal-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——七要素齐备核验（研究背景缺口、可证伪问题、可考核目标、依赖关系技术路线、分阶段里程碑、四类风险预案、预期成果）、1 对 1 要素闭合矩阵（`element-alignment-matrix.csv`）、周期上限与分项经费精确核算闭合（`stage-plan-and-budget.csv`）、风险触发信号/决策时点/非空洞备选方案核验（`risk-register.csv`）、直接可编辑成稿落盘（`research-proposal-draft.md`）、5 级无损原文引文溯源（`evidence-traceability.json`）、子句级防夸大门禁（拦截“首次/国际领先/填补空白”、将拟开展计划伪称为已完成实验或已获伦理批件）、缺失信息待确认台账与独立核验脚本 `verify_research_proposal.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`，含 `verify_research_proposal.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：目标漏映入对齐矩阵拦截、阶段计划超期拦截、经费明细不平或超预算拦截、空洞风险备选方案拦截、伪造原文引文拦截、未否定夸张口号/伪造伦理批准过宣称拦截），本地演示数据均明确标注为合成示例。
