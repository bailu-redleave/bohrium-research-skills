# SUBMISSION — `citation-fact-auditor` (`v1.0.0`)

## 好任务（Problem Worth Solving）

论文引用与事实核验最容易出现四类失误：把“参考文献存在”误当成“引文语义支持正文论断”；对本无缺陷的维度强行捏造问题（planted defects）；把被引文献的观点错归为稿件作者主张；以及脱离具体页/段/表定位泛泛点评，导致审稿人无法复核。

## 好作品（Architecture & Usage）

`citation-fact-auditor` 复用经过实战验证的六维诚实审查骨架，提供零外部依赖 Python 3.9+ 引用与事实核验引擎（`scripts/fact_audit_engine.py`）：

1. **`init`**：全量盘点 `/input/` 论文全文、参考文献快照与补充材料（含可选静默 PyMuPDF），记录不可变 SHA-256，生成 32 KB `corpus-digest.md`、`sources-inventory.csv`、`audit-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性审查门禁——全覆盖六类审查维度（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）且诚实支持 `pass_no_defect_found` / `needs_human_verification`（绝不强造缺陷）、四态引文支持判定（`fully_supported` / `partially_supported` / `unsupported` / `indeterminate`，显式区分“引文存在”与“引文支持论断”）、五类分级问题清单与说话人角色区分（`manuscript_author` vs `cited_prior_work`）、精确页/段/表定位与可执行修改建议、5 级无损原文引文锚定（同时校验正文引文与参考源引文）及反过度宣称门禁，并自动产出 `citation-support-matrix.csv`、`findings-ledger.csv`、`facet-summary.json`、`operations-log.json` 与独立核验脚本 `verify_citation_audit.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`，含 `verify_citation_audit.py` 独立复核）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：漏审六类维度拦截、非法引文支持判定拦截、维度标为 `issues_found` 却无对应问题条目拦截、缺少定位或修改建议拦截、伪造原文引文拦截、未否定实时外网核验过宣称拦截）；所有本地演示数据均为合成示例，不冒充平台测评分数。
