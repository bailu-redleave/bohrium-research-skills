# 科研选题、创新性边界与条件可行性评估规范（Domain Rules）

## 1. 可证伪研究问题五要素
- `research_object`：明确研究对象/系统/人群与边界条件；
- `key_variables`：自变量、干预/方法机制、因变量与控制变量；
- `comparison_baseline`：公平可比的现有最强基线或标准对照；
- `expected_claim`：可量化或可判定的预期效果/机理命题；
- `falsification_condition`：何种观测结果或对照失利将直接推翻该命题。

## 2. 创新点五类界定与覆盖判定
- `novelty_type`：`method_innovation`（新方法/机制）| `data_or_resource_innovation`（新数据/基准/资源）| `scenario_transfer`（已知方法跨场景迁移）| `conclusion_revision`（修正既有结论/边界条件）| `already_covered`（已被已有工作实质覆盖）。
- `coverage_verdict`：`novel_within_corpus` | `partially_covered` | `already_covered` | `unverifiable_in_corpus`。
- 强制规则：`already_covered` 不可搭配 `novel_within_corpus`；每条创新点须提供 `delta_boundary` 与最近文献的精确边界差异，严禁将本地语料未检出写成“全球首次”。

## 3. 条件可行性与前提核查
- 必查维度：数据（`data`）、算力（`compute`）、实验条件（`experimental_conditions`）、时间窗口（`timeline`）、团队/工程能力（`personnel_capability`）。
- `premise_status`：`verified_from_input`（输入材料证实）| `explicit_assumption`（合理假设待验）| `blocking_constraint`（阻塞约束）| `missing_prerequisite`（缺失前提）。
- `overall_verdict`：`conditionally_feasible`（须列明 `conditions_for_success[]`）| `high_risk_needs_redesign` | `infeasible_under_constraints` | `insufficient_information`。

## 4. 反面证据与有界声明
- 强制登记反面或限制性证据（`conflicting_evidence[]`），区分材料事实、合理推断与待验证假设，不宣称已完成实体实验或全球文献完备性。
