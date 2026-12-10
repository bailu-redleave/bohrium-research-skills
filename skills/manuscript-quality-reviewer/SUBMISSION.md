# SUBMISSION — `manuscript-quality-reviewer` (`v1.0.0`)

## 好任务（Problem Worth Solving）

投稿前与同行评审阶段的论文质量审查面临五大痛点：输出停留在笼统评语而无逐条定位；重复运行口径不固定；引用或数据矛盾缺少双锚点原文佐证；把学科惯例或报告不全误报为致命方法缺陷；以及解析失败或材料缺失时静默跳过。

## 好作品（Architecture & Usage）

`manuscript-quality-reviewer` 继承并扩展高分验证的六维诚实审查架构，提供零外部依赖 Python 3.9+ 论文质量与结构完整性审查引擎（`scripts/quality_review_engine.py`）：

1. **`init`**：全量盘点稿件文本、PDF（可选静默 PyMuPDF）及图表/参考文献，自动抽取章节标题结构图并记录不可变 SHA-256，生成 32 KB `corpus-digest.md`、`sources-inventory.csv`、`review-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——强制覆盖六类审查维度（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）且诚实支持 `pass_no_defect_found` / `needs_human_verification`（绝不强造缺陷）、显式核对三项结构一致性（摘要与正文、引言问题与结论、方法与结果）、严格区分实质方法缺陷（`substantive_method_flaw`）/ 报告缺项（`reporting_completeness_gap`）/ 学术规范（`publishability_normative`）/ 建议项以控制误报、说话人角色分离、双锚点 5 级无损原文引文锚定（`verbatim_quote` + `counter_quote`）与可执行修订建议，并自动产出 `quality-findings.csv`、`facet-scorecard.json`、`operations-log.json` 与独立核验脚本 `verify_quality_review.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含双锚点交叉章节矛盾核验与 `verify_quality_review.py` 独立复核）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：漏审六维检查项拦截、缺失结构对齐检查拦截、非法问题类别/严重度拦截、维度标 `issues_found` 无对应条目拦截、伪造双锚点原文引文拦截、未否定外网查重/录用过宣称拦截）；所有本地示例均明确标注为合成演示数据，不冒充平台测评分数。
