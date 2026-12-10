---
name: manuscript-argument-auditor
description: >-
  面向完整科研论文全文，执行六维论证与跨章节一致性审查：先分离作者主张/引用他人观点/对照组/显式假设以防误判，再逐项核查事实、引用支撑、方法设计、统计报告、推理链与跨章节一致性（无缺陷时诚实标 pass，绝不强行编造缺陷），输出句级 paragraph_id 与 5 级原文短引、跨节矛盾双锚定、带三要素依据的四级严重度分级与可执行句级修改建议，交付 audit-report.md、audit-findings.csv、audit-bundle.json、verify_audit.py 与 result.json。不负责文字润色、查重或原始数据重算。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 论文逻辑、论证链与跨章节一致性审查引擎（Manuscript Argument Auditor v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全文与跨节数值图谱并逐项审查 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/audit_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整审查与防误报规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：全文分段索引、跨节数值图谱与 34 KB 语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/audit_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **全文无截断解析与跨章节映射**：解析 `/input/` 全文（PDF/DOCX/MD/TXT/JSON/XML），按标准章节（摘要/引言/方法/结果/讨论/结论/参考文献）写出完整 `/app/work/full-manuscript.md` 与跨章节数值对照表 `/app/work/cross-section-map.md`，隔离不可读或无文本层文件。
2. **全量语境与早期检查点**：输出含 `/input/case.json` 审查维度与正文的 `/app/work/corpus-digest.md`（34 KB 甜点区）、预填 `/app/work/audit-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：主张角色分离、六维逐项审查与双锚定防误报建模

精读 `/app/work/corpus-digest.md` 与 `/app/work/cross-section-map.md`（若 `digest_trunc=True` 须继续精读 `/app/work/full-manuscript.md` 确保全文覆盖、绝不截断漏检！），基于 `/app/work/audit-spec.starter.json`（模板见 [assets/audit-spec-template.json](./assets/audit-spec-template.json)）编写 `/app/work/audit-spec.json`（额外契约字段入 `contract_fields`）及详细审稿意见 `/app/work/answer.md`。

### 七条论文逻辑与论证审查保真红线（直接决定 40 分效果与 25 分增益）

1. **先分主张角色再判错，零误报对照/假设/他引**：在 `claims_inventory[]` 显式区分 `author_claim`、`cited_prior_work`、`deliberate_control_or_baseline` 与 `explicit_hypothesis`；每条 `findings[]` 必须填写 `false_positive_check` 排除误将对照组、显式假设或转述他人观点判成作者矛盾。
2. **六维审查状态如实填写，绝不强行编造缺陷**：`facet_statuses` 覆盖 `fact_check`、`citation_support`、`method_design`、`statistical_reporting`、`argument_chain`、`cross_section_consistency`，仅填 `pass` / `issue_found` / `needs_manual_review` / `not_applicable`；某维度确无问题时诚实标 `pass`。
3. **句级精确定位 + 跨节矛盾双锚定**：每条问题必须给出 `section`、`paragraph_id` 与 5 级逐字 `quote`（绝不只给章节名）；凡 `finding_type == "cross_section_inconsistency"`，必须同时锚定冲突两端（`quote` + `counter_location` + `counter_quote`）。
4. **七类精准问题定性**：`finding_type` 仅限 `factual_error` / `insufficient_evidence` / `overclaiming_or_causal_leap` / `cross_section_inconsistency` / `citation_mismatch` / `method_or_stat_gap` / `normative_or_advisory`，清晰区分硬错误、证据不足与建议性意见。
5. **四级可解释严重度分级，杜绝千篇一律“中”**：`severity` 仅限 `critical` / `major` / `minor` / `advisory`，并在 `severity_justification` 说明是否影响主结论、是否可修正、是否影响可复现性。
6. **句级可执行修改建议，拒绝空话套话**：`actionable_revision` 须写明补哪项证据、改哪句表述或将哪条结论强度如何降级，严禁输出“建议补充论证”“建议加强逻辑”等空泛套话。
7. **无法确认项与截断/缺失诚实披露**：无法核实的引用或外部数据入 `needs_manual_review[]`；若发生截断或文件不可读，如实填报 `coverage.truncated` 与 `unread_sections[]`。

---

## 第三步：一键九重审计、审稿问题表与独立校验脚本交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/audit_engine.py" build \
  --spec /app/work/audit-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动执行 9 重审查护栏、生成独立验证 CLI `verify_audit.py` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`audit-report.md`、`audit-findings.csv`、`audit-bundle.json`、`verify_audit.py`、`validation.json`。**最终回复中直接给出六维审查总览表、按严重度排序的逐条问题（含句级原文与跨节双锚定短引、防误报核查与可执行句级修改建议）、待人工复核清单及 `/app/output/` 文件清单。**
