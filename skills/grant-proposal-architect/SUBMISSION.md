# SUBMISSION — `grant-proposal-architect` (`v1.0.0`)

## 好任务（真实科研痛点与价值）

基金申请书写作中，基础 Agent 普遍存在四类导致函评直接失分的典型缺陷：
1. **口号化立项与空泛创新**：立项依据堆砌宏观政策口号，创新点滥用"国际领先、国内首创、填补空白、首次实现"等无法核验的修饰词，缺少与具体已有工作的明确差异定位；
2. **七要素割裂脱节**：出现"研究目标写三条、研究内容写两块、技术路线和考核指标另说一套"的结构性错位；
3. **归属混淆与状态越界**：把外部作者已发表的原论文误写为"申请人前期研究成果"，把尚未开展的拟研究内容与已完成基础混为一谈，或将任务工单当作真实资助机构官方政策；
4. **无法逐句溯源与复核**：交付泛泛写作建议而非可直接插入申请书的可编辑章节稿，第三方评审无法核查某句论断是否站得住。

## 好作品（方案架构、用法与边界）

`grant-proposal-architect v1.0.0` 是纯 Python 3.9+ 标准库零依赖（PDF 可选静默调用 PyMuPDF）的七要素基金申请书写作与一致性门禁 Skill，通过 `init -> build --strict` 两步闭环工作流交付可直接进入申请书的可编辑章节稿与三级溯源账本：
- **Step 1 (`init`)**：全量盘点 `/input/` 科研材料，原生解析 `/input/case.json` 与 `/input/organizer-workorder.json`，生成 32 KB `corpus-digest.md`、`inputs-inventory.csv`、`grant-spec.starter.json` 及诚实 `partial` 检查点。
- **Step 2 (`build --strict`)**：执行 7 项确定性写作硬门禁：
  1. **七要素齐备性与具体差异校验**：强制交付立项依据、科学问题、研究目标、研究内容、创新点（必须绑定 `prior_work_baseline` 与 `concrete_delta`）、技术路线（含风险与备选方案）、研究基础与可行性；
  2. **目标—内容—路线—指标 1-to-1 对齐闭环**：校验 `alignment_matrix[]` 中每条 `objective_id` 均闭环映射到合法 `content_ids`、`route_step_ids` 与 `kpi_or_deliverable`；
  3. **已完成 vs 拟开展 & 外部作者 vs 真实申请人严格分界**：校验 `foundation_and_claims[]` 中的 `completion_status` 与 `attribution_owner`，禁止将缺失的真实申请人证据标为 `completed`，并强制输出 `applicant_confirmations_required[]`；
  4. **段落—要素—原句三级无损溯源**：通过 `snap_quote_5level` 核验 `paragraph_traceability[]` 中每条原句真实存在于 `/input/`；
  5. **子句级否定感知反空洞吹嘘门禁**：拦截未经否定的"国际领先/国内首创/填补空白/first ever/world-leading"修饰词；
  6. **子句级否定感知政策与归属越界门禁**：拦截将工作单误称真实资助机构官方政策、或将外部作者原论文归功于申请人的越界表述；
  7. **纯后端可编辑交付与独立复核脚本**：生成可直接编辑的 `grant-draft-sections.md`、`element-alignment-matrix.csv`、`evidence-traceability.json`、`operations-log.json`、`result.json` 与 `verify_grant_proposal.py`。

## 好效果（可复现对照与消融验证）

本 Skill 不虚构平台测试分数，所有本地验证结果均由可复现测试脚本直接运行产出：
- **最小示例端到端测试**（`tests/test_workflow.py`）：在包含 `sample-case.json`、`organizer-workorder.json` 与外部作者原论文的输入包上，`init -> build --strict -> verify_grant_proposal.py` 全部零警告通过，完整交付 7 要素可编辑稿件与 `[APPLICANT_CONFIRM_REQUIRED]` 清单。
- **6 项确定性对抗消融探针**（`benchmarks/run_ablation.py`）：对 6 类基线 Agent 典型错误（缺失核心要素、目标未映射到技术路线/KPI、将缺失申请人证据误标为 `completed`、编造无法溯源的引文、植入未否定的"国际领先/填补空白"吹嘘词、植入"真实资助机构正式官方指南"越界宣称）实现 **6/6 (100%) 确定性拦截**，并确保 `/input/` SHA-256 只读不可变与零 `.pyc` 泄漏。
