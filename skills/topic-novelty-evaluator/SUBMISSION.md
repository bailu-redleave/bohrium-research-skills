# 参赛提交说明 — 科研选题与创新性评估（Topic Novelty Evaluator v1.0）

## 1. 好任务

立项与选题论证最致命的 AI 幻觉是：给出一篇四平八稳的通用综述，把“未检索到”包装成“全球首次”，把场景迁移包装成方法/理论创新，只挑选支持性文献忽略反面证据，并用一句空洞的“技术路线可行”掩盖数据/算力/实验前提缺陷。本作品面向真实多源文献与有界约束提案场景，将选题评估固化为可证伪、可回链、有前提与风险边界的四支柱结构化流水线。

## 2. 好作品

- **两步确定性流水线（`init` → `build`）**：纯 Python 3.9+ 标准库实现（`scripts/eval_engine.py` + `scripts/core_guardrails.py`），无强制外部依赖，支持 PDF/DOCX/MD/TXT/CSV/TSV/JSON/BibTeX/XML。
- **核心四支柱与九重护栏**：
  1. 可证伪研究问题 5 要素拆解（对象、关键变量、比较基线、预期结论、证伪条件）；
  2. 100% 文献纳排登记 + 已有工作多维比较矩阵（含 `incomparability_reason` 与 5 级原文短引核验）；
  3. 五类创新边界分类（`method_innovation` / `data_or_resource_innovation` / `scenario_transfer` / `conclusion_revision` / `already_covered`）与 `delta_boundary` 增量划界；
  4. 条件可行性与失败风险逐前提审查（区分 `verified_from_input` / `explicit_assumption` / `blocking_constraint` / `missing_prerequisite`）；
  5. 反面冲突证据登记、有限语料反越界守卫（拦截“全球首次/已完成实体实验”等越界声明）与独立复核 CLI `verify_evaluation.py`。

## 3. 好效果

在本地合成对照消融基准（`benchmarks/run_ablation.py`，不涉及平台隐藏测试集）中，6 组高频对抗故障（缺少证伪条件、漏筛文献、矛盾创新定性、无前提条件的可行性断言、遗漏反面证据、越界宣称全球首次/已完成实验）全部实现 6/6 精准拦截；在 `examples/minimal-demo/` 上通过 `--strict` 零告警且 `verify_evaluation.py` 复核 `errors=0`。实际测评表现以官方 DeepSeek Harness 自动结果为准。
