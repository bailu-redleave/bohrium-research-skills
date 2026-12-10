# SUBMISSION — `study-quality-assessor` (`v1.0.1`)

## 好任务（真实科研痛点与价值）

科研文献质量评价是文献筛选、证据综合与课题立项的关键前置环节，但现有通用 Agent 在处理论文质量评价时普遍存在三大痛点：
1. **泛化摘要替代维度评价**：习惯性输出"研究设计合理、样本量适中、结论可靠"的笼统评语，而不按文献类型拆解研究设计、证据充分性、偏倚风险和报告完整性四个维度；
2. **无定位、无原句支撑的孤立分级**：直接给出"高/中/低质量"标签，却不说明阈值来源，也无法让第二位复核者回溯到原文的页码、章节或表格；
3. **缺失信息强行补齐与越界宣称**：遇到仅有摘要、关键统计缺失或本地快照不全时，倾向于脑补一个"看似合理"的通过结论，甚至宣称已联网实时检索或具备全球最新性，严重破坏科研复核可靠性。

## 好作品（方案架构、用法与边界）

`study-quality-assessor v1.0.0` 是一个零外部依赖（Python 3.9+ 纯标准库，PDF 可选静默调用 PyMuPDF）的证据锚定型文献研究质量评价 Skill，采用确定性两步闭环（`init -> build --strict`）：
- **Step 1 (`init`)**：全量盘点 `/input/` 下本地科学文献、Crossref/EuropePMC/出版商元数据快照、保留引文图及本地增量导入状态，生成 SHA-256 清单、32 KB `corpus-digest.md`、`appraisal-spec.starter.json` 及诚实 `partial` 检查点。
- **Step 2 (`build --strict`)**：执行 8 项确定性质量评价硬门禁：
  1. **四维 + 研究类型匹配校验**：强制覆盖 `study_design`、`evidence_sufficiency`、`bias_risk`、`reporting_completeness`；
  2. **四级偏倚风险分类**：严格限定为 `explicitly_present`（明确存在）、`possibly_present`（可能存在）、`no_indication`（未见迹象）、`insufficient_evidence`（证据不足）；
  3. **缺证据诚实弃权门禁**：若文献为 `abstract_or_metadata_only` 或 `unreadable_or_missing`，禁止在 `bias_risk` / `reporting_completeness` 给出 `no_indication`，必须显式弃权；
  4. **句子/表格级 5 级无损原文锚定**：所有非弃权条目必须提供 `locator`（页码/章节/图表）并通过 `snap_quote_5level` 与 `/input/` 原文核验一致；
  5. **可解释确定性分级闭合**：依据显式阈值规则自动复算 `overall_grade`，拦截与各维度结果冲突的孤立等级标签；
  6. **人工复核裁决与量表迭代挂钩**：强制输出 `human_review_hooks[]`，记录分歧触发条件、裁决规则与量表改进动作；
  7. **子句级否定感知越界拦截**：拦截未经否定的"实时联网检索/全球最新性/替代同行评审或临床决策"宣称；
  8. **独立可复现交付物**：同步输出 `quality-appraisal-table.csv`、`bias-grading-summary.json`、`operations-log.json`、`quality-appraisal-report.md`、`result.json`（严格适配 `/input/case.json` `output_contract`）以及独立核验脚本 `verify_study_quality.py`。

## 好效果（可复现对照与消融验证）

本 Skill 不虚构平台榜单分数，所有本地验证结果均由仓库内可复现脚本直接执行产出：
- **最小示例端到端测试**（`tests/test_workflow.py`）：在包含 1 篇本地全文实验研究 + 1 篇仅含摘要/元数据的 Crossref 快照文献的双案例上，`init -> build --strict -> verify_study_quality.py` 全部零警告通过，自动将仅有摘要的文献正确归入 `abstained_insufficient_evidence` 而非伪造通过等级。
- **6 项确定性对抗消融探针**（`benchmarks/run_ablation.py`）：对 6 类典型基线 Agent 缺陷（缺失核心维度、非法偏倚等级、仅有摘要却给出 `no_indication`、篡改无法在原文定位的伪造引文、孤立 `overall_grade` 与阈值规则冲突、未否定实时联网/全球最新性越界宣称）实现 **6/6 (100%) 确定性拦截**，并保持输入目录 SHA-256 只读不可变与零 `.pyc` 泄漏。
