# 参赛提交说明 — 论文论证与章节一致性审查（Manuscript Argument Auditor v1.0）

## 1. 好任务

论文逻辑与跨章节一致性审查中，通用 Agent 的七大痛点非常集中：把审查写成通读感想、定位只到章节名、把对照组/显式假设/引用他人观点误报为作者自相矛盾、严重度千篇一律标“中”、给出“建议加强逻辑”类不可执行空话、长文截断仍宣称全文审完、以及缺乏可核验记录。本作品面向完整论文全文，通过主张角色先置分离、双锚定跨节矛盾核对与九重确定性护栏，将审稿意见提升至可逐句核对、可直接改稿的专业标准。

## 2. 好作品

- **两步极简闭环（`init` → `build`）**：纯 Python 3.9+ 标准库核心（`scripts/audit_engine.py` + `scripts/core_guardrails.py`），自动生成无截断 `full-manuscript.md` 与 `cross-section-map.md`（按摘要/引言/方法/结果/讨论/结论对照全篇数值与承诺）。
- **核心九重护栏**：
  1. 主张角色先置分离（`author_claim` / `cited_prior_work` / `deliberate_control_or_baseline` / `explicit_hypothesis`）+ 逐条必填 `false_positive_check`；
  2. 六维审查状态表（允许诚实 `pass`，绝不强行编造缺陷）；
  3. 七类问题定性 + 四级严重度（`critical`/`major`/`minor`/`advisory`）及三要素分级依据；
  4. 句级 `paragraph_id` + 5 级逐字短引核验，且 `cross_section_inconsistency` 强制双锚定（主引 + 反方位置与反方原文短引）；
  5. 拦截“建议加强逻辑/补充论证”类空泛套话的句级可执行建议守卫 + 独立复核 CLI `verify_audit.py`。

## 3. 好效果

在本地合成对照消融基准（`benchmarks/run_ablation.py`，与平台隐藏正式案例无关）中，6 组高频对抗故障（跨节矛盾缺第二锚定引文、缺少 `severity_justification`、空泛套话“建议加强逻辑”、缺少 `false_positive_check`、伪造原文短引、漏填六维审查状态）实现 6/6 精准拦截；在 `examples/minimal-demo/` 上通过 `--strict` 零告警且 `verify_audit.py` 复核 `errors=0`。实际测评表现以官方 DeepSeek Harness 自动结果为准。
