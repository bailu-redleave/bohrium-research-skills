---
name: paper-claim-data-extractor
description: >-
  面向 /input/target-fields.json 与真实科研论文（含正文、表格、图注与补充说明），执行逐字段 100% 覆盖的结构化结论与数据提取：原样保留标量数值、单位、误差、统计量、实验条件与比较基线，严格分离 reported/not_reported/source_conflict/extraction_failed（严禁将未报告字段填成 0 或猜测值），区分实测数据/明确结论/限制条件/推测性表述，并逐条绑定精确 paragraph_id 与 5 级逐字原文短引，交付 extracted-fields.csv、extraction-report.md、extraction-bundle.json、verify_extraction.py 与 result.json。
license: MIT
metadata:
  version: "1.0.1"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 文献结论与数据同源结构化提取引擎（Paper Claim & Data Extractor v1.0.1）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读目标字段表与论文原文逐项抽取 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/extract_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整抽取口径与认知分级规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：加载 `/input/target-fields.json`、全段落索引并输出 34 KB 摘要（1 条命令）

先并行读取 `/input/task.md`、`/input/case.json` 与 `/input/target-fields.json`（若存在），再运行：

```bash
python3 "$SKILL_ROOT/scripts/extract_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **目标字段与多源内容索引**：读取 `/input/target-fields.json` 全部 `field_id`，扫描论文 PDF/DOCX/MD/TXT/JSON/XML 的正文、表格与图注，写出完整 `/app/work/full-paper-paragraphs.md` 并隔离不可读/无文本扫描件。
2. **全量语境与早期检查点**：输出含完整契约、`target-fields.json` 与论文段落的 `/app/work/corpus-digest.md`（34 KB 甜点区）、逐字段候选段落表 `/app/work/field-candidates.md`、100% 预填 `/app/work/extract-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：逐字段精确抽取（数值/单位/条件同源绑定 + 未报告绝不填 0 + 认知分层）

精读 `/app/work/corpus-digest.md`、`/app/work/field-candidates.md`（若正文超 34 KB 则继续读 `/app/work/full-paper-paragraphs.md` 保证零遗漏），基于 `/app/work/extract-spec.starter.json`（模板见 [assets/extract-spec-template.json](./assets/extract-spec-template.json)）编写 `/app/work/extract-spec.json`（额外契约字段入 `contract_fields`）及完整说明 `/app/work/answer.md`。

### 七条文献结论与数据抽取保真红线（直接决定 40 分效果与 25 分增益）

1. **100% 覆盖 `/input/target-fields.json` 的每个 `field_id`**：每个目标字段必须输出 1 条结构化记录，零遗漏。
2. **四级精准状态 + 未报告绝不填 `0` 或猜测值**：`status` 仅限 `reported` / `not_reported` / `source_conflict` / `extraction_failed`。**凡 `not_reported` 或 `extraction_failed`，`scalar` 必须为 `null`（绝不可填 `0`、空臆测值或默认占位符）！**
3. **标量、单位、误差、统计量与比较基线原样保真**：`scalar`、`units`、`error_or_uncertainty`、`statistic` 与 `comparator` 须与原文字面严格一致（不做静默单位换算或四舍五入），引擎自动核验 `scalar` 数值词元是否原样存在于所引段落。
4. **数值与成立条件同源绑定**：每条 `reported` 记录必须填写 `experimental_condition`（样本、实验设置、温度/时间/数据集/剂量等），绝不让数值脱离语境裸奔。
5. **四级认知分层，严禁把推测改写成定论**：`claim_type` 仅限 `measured_data` / `explicit_conclusion` / `limitation` / `speculative`；原文含 `may`/`suggests`/`可能`/`提示` 等保留措辞时严禁标为 `explicit_conclusion`。
6. **跨处数值冲突显式披露**：若摘要、正文与表格同一指标存在不一致，标 `status: "source_conflict"` 并在 `conflict_detail` 同时列出冲突双方位置与原值。
7. **精确 `paragraph_id` + 5 级逐字原文短引回链**：每条已报告字段必须附真实段落/表格/图注位置与连续逐字 `quote`（语义核对与字面匹配并重）。

---

## 第三步：一键九重审计、多表输出与独立校验脚本交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/extract_engine.py" build \
  --spec /app/work/extract-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动执行 9 重护栏、生成独立校验 CLI `verify_extraction.py` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`extraction-report.md`、`extracted-fields.csv`、`extraction-bundle.json`、`verify_extraction.py`、`validation.json`。**最终回复中直接给出全量目标字段抽取对照表（含标量/单位/统计量/实验条件/对照/状态与定位）、未报告与冲突清单及 `/app/output/` 文件清单。**
