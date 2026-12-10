# SUBMISSION — `academic-compliance-auditor` (`v1.0.0`)

## 好任务（Problem Worth Solving）

开展科研稿件学术规范与合规检查时，通用 Agent 常将“缺少伦理/利益冲突声明”与“已证实学术不端”混为一谈，或对纯计算研究机械报错“缺少动物伦理批准”，甚至在干净稿件上强行捏造不端指控或虚报已联网查重。

## 好作品（Architecture & Usage）

`academic-compliance-auditor` 提供零外部依赖 Python 3.9+ 学术规范与合规审计引擎（`scripts/quality_review_engine.py`），面向完整科学全文核验伦理/知情同意、利益冲突与资助、数据与代码可得性、作者贡献归属、引用规范与报告准则，显式区分 `pass_no_defect_found` / `not_applicable_in_input` / `reporting_completeness_gap` / `publishability_normative` / `needs_human_verification`，内置说话人归属分离、双锚点 5 级无损原文回贴及独立核验脚本 `verify_quality_review.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`）与 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`），在合成夹具上实现 6/6 确定性拦截，杜绝强行捏造不端结论或离线越界宣称。
