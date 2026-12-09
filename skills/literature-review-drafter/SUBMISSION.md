# 参赛提交说明 — 文献综述生成（Literature Review Drafter v1.0）

## 1. 好任务

传统 AI 写文献综述的四大顽疾是：筛选标准与写作脱节、主题套用“背景-方法-挑战-展望”万能框架、句子读着通顺但所引文献并不支持（或将仅摘要/争议证据拔高成“已被证明”）、以及把反面冲突抹平为平滑叙事线。本作品面向真实多源科研文献快照，将筛选、内生主题归纳、证据表构建与强度校准草稿编织为逐句可反向审计的紧耦合流水线。

## 2. 好作品

- **两步极简闭环（`init` → `build`）**：纯 Python 3.9+ 标准库实现（`scripts/review_engine.py` + `scripts/core_guardrails.py`），无强制外部依赖，支持 PDF/DOCX/MD/TXT/CSV/TSV/JSON/BibTeX/XML。
- **核心机制与九重护栏**：
  1. 先置纳排协议 + 100% 文献筛选台账（显式区分全文与 `abstract_only_included`，并对仅摘要证据强制封顶 `limited_abstract_only`）；
  2. 语料内生主题校验（自动拦截裸用 `Background`/`Methods`/`Challenges`/`Future Work` 等套话主题）；
  3. 结构化证据表 `evidence-table.csv` + 5 级无损原文短引自动核验；
  4. 草稿段落 `[EV-xx]` 反向回链审计与证据强度-措辞校准守卫（拦截非 `established` 证据下的“conclusively proven / 已被完全证明”绝对表述）；
  5. 正反冲突并列呈现、有据研究空白、有限语料反越界守卫及独立复核 CLI `verify_review.py`。

## 3. 好效果

在本地合成对照消融基准（`benchmarks/run_ablation.py`，与平台隐藏正式案例无关）中，6 组高频对抗故障（套话通用主题、仅摘要文献冒充 `established`、草稿悬空不存在的 `[EV-99]` 引用、非确立证据使用绝对化措辞、抹平冲突证据、越界宣称全网覆盖）实现 6/6 精准拦截；在 `examples/minimal-demo/` 上通过 `--strict` 零告警且 `verify_review.py` 反向审计 `errors=0`。平台实际表现以官方 DeepSeek Harness 测评结果为准。
