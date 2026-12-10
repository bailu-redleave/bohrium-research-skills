# 参赛提交说明 — 文献结论与数据提取（Paper Claim & Data Extractor v1.0.2）

## 1. 好任务

从真实科研论文正文、表格与图注中按指定字段表（`/input/target-fields.json`）抽取结论与数值时，通用 Agent 的五大典型错误是：漏抽字段、把原文未报告项错填为 `0` 或猜测值、剥离数值成立的实验条件与比较基线、静默换算/改写原文字面数值、以及把讨论中的推测性表述（`may`/`suggests`）拔高成确定结论。本作品通过字段驱动的九重确定性护栏，将结论与数据提取固化为可逐格回链、可独立复核的流水线。

## 2. 好作品

- **两步极简闭环（`init` → `build`）**：纯 Python 3.9+ 标准库核心（`scripts/extract_engine.py` + `scripts/core_guardrails.py`），自动加载 `/input/target-fields.json` 与论文全部正文/表格/图注。
- **核心九重护栏**：
  1. 100% `field_id` 目标覆盖审计；
  2. 四级状态（`reported`/`not_reported`/`source_conflict`/`extraction_failed`）+ 严禁未报告填 `0` 守卫；
  3. `scalar` / `units` / `statistic` / `experimental_condition` / `comparator` 同源绑定与 `scalar` 数值字面保真核查；
  4. `source_conflict` 双源冲突必填披露；
  5. 四级认知分层（`measured_data`/`explicit_conclusion`/`limitation`/`speculative`），拦截将含 `may`/`suggests` 的推测句标成确定结论；
  6. 5 级无损原文短引对齐 + 独立校验 CLI `verify_extraction.py`。

## 3. 好效果

在本地合成对照消融基准（`benchmarks/run_ablation.py`，与平台隐藏正式案例无关）中，6 组高频对抗故障（漏抽 `field_id`、将 `not_reported` 填成 `0`、`reported` 字段缺少实验条件、`scalar` 数值字面漂移、推测句误标 `explicit_conclusion`、`source_conflict` 缺冲突说明）实现 6/6 精准拦截；在 `examples/minimal-demo/` 上通过 `--strict` 零告警且 `verify_extraction.py` 复核 `errors=0`。实际测评表现以官方 DeepSeek Harness 自动结果为准。
