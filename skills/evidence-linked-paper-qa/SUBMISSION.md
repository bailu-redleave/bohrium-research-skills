# 参赛提交说明 — 带原文证据的文献智能问答（Evidence-Linked Paper QA v1.0）

## 1. 好任务

科研文献问答的核心痛点不是“写一段流畅概括”，而是：跨方法/结果/表格/讨论综合回答复杂中文子问时，通用 Agent 经常漏答子问、篡改或四舍五入原文数值与单位、剥离实验条件、把作者推测或自身推断写成实测事实、编造不存在的段落号或将原文未报告的信息硬编出来。本作品将全段落索引、逐题条件/数值保真、报告 vs 推断分层与 5 级原文回链固化为确定性验证闭环。

## 2. 好作品

- **两步极简闭环（`init` → `build`）**：纯 Python 3.9+ 标准库实现（`scripts/qa_engine.py` + `scripts/core_guardrails.py`），零外部依赖，动态兼容 `/skills/literature-qa` 与 `/skills/weekly-skill` 安装路径，并双路径同步写出 `/app/output/result.json` 与 `/app/answers.json`。
- **核心八重护栏**：
  1. 原样保留 `case_id`、`paper_id`、`material_version` 与原始 `paragraph_id`；
  2. 100% 题目覆盖与四级状态（`answered`/`partial`/`insufficient_evidence`/`input_error`）+ `unanswered_parts[]` 一致性审计；
  3. `reported` vs `inferred` 论断分层 + 真实 `paragraph_id` 存在性检查；
  4. 5 级无损原文短引自动对齐核验；
  5. `reported` 论断数值词元保真守卫（拦截擅自改写/编造原文未出现数值）；
  6. 完整 `coverage` 阅读范围披露与独立复核 CLI `verify_qa.py`。

## 3. 好效果

在本地合成对照消融基准（`benchmarks/run_ablation.py`，与平台隐藏正式案例无关）中，6 组高频对抗故障（漏答问题、编造不存在的 `paragraph_id`、伪造原文短引、`reported` 论断数值篡改、`partial` 状态缺失 `unanswered_parts`、非法 `kind` 标签）全部实现 6/6 精准拦截；在 `examples/minimal-demo/` 上通过 `--strict` 零告警且 `verify_qa.py` 独立复核 `errors=0`。平台实际成绩以官方 DeepSeek Harness 自动测评结果为准。
