# SUBMISSION — `methods-stats-reviewer` (`v1.0.0`)

## 好任务（Problem Worth Solving）

审阅科研论文研究方法与统计分析时，通用 Agent 常出现两类极端失误：要么漏检伪重复、数据泄漏、多重检验未校正或方法与结果口径冲突等实质缺陷，要么为了显得“严格”在干净章节强行捏造不存在的缺陷，或把所引前人文献的局限错误归咎于当前稿件作者。

## 好作品（Architecture & Usage）

`methods-stats-reviewer` 提供零外部依赖 Python 3.9+ 研究方法与统计专项审阅引擎（`scripts/quality_review_engine.py`），面向完整科学全文执行方法-结果结构一致性对照、六维诚实评估（显式支持 `pass_no_defect_found` 杜绝强行找茬）、实质方法缺陷 vs 报告缺项 vs 发表规范分层、作者与所引前人文献说话人归属分离、双锚点 5 级无损原文回贴及独立核验脚本 `verify_quality_review.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`）与 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`，拦截缺失核心维度、非法分类标签、伪造原文短引、未区分说话人归属与越界宣称），本地演示均为合成夹具。
