---
name: annotation-knowledge-vault
description: >-
  面向含多格式科研文献、批注高亮、页边笔记、剪藏、重复副本与版本说明的真实资料库，构建“批注提取—笔记结构化—有依据知识关联—多维可检索入库”确定性闭环：保留批注类型（highlight/underline/margin_note/handwritten_ocr/web_clip/text_excerpt）、颜色标签、页码/位置与 5 级无损原文短引，将批注整理为分类结构化笔记，执行防过度连接的有依据关联与跨版本批注归并，生成多维检索索引 vault-index.json、可运行检索脚本 search_vault.py 与 result.json。不适用于论文润色、开放式文献检索或无源文本的自由总结。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 文献批注整理、结构化笔记与检索引擎（Annotation Knowledge Vault v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全量批注与笔记建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/annot_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`；遇到 PDF 时静默尝试 `PyMuPDF` 抽取真实批注与坐标，无文本层扫描件显式隔离不编造）。完整规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：一键盘点文件、抽取原始批注与全量语境（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/annot_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **文件体检与多载体批注抽取**：扫描 `/input/` 全部真实文件（SHA-256、完全重复簇、损坏/加密/无文本层扫描件），自动抽取 PDF 原始批注（高亮/划线/批注/手写及页码、坐标、颜色）与 Markdown/TXT 摘录标记至 `/app/work/material-index.json`。
2. **全量语境与早期检查点**：输出含完整 `/input/case.json` 契约与全量文档正文的 `/app/work/corpus-digest.md`、`/app/work/case-brief.md`、预填 `/app/work/vault-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：批注锚定、结构化笔记与有依据知识关联建模

精读 `/app/work/corpus-digest.md`、`/app/work/case-brief.md` 与 `/input/` 真实材料（含行政版本说明、别名与工单检索问题），基于 `/app/work/vault-spec.starter.json`（样例见 [assets/vault-spec-template.json](./assets/vault-spec-template.json)）编写 `/app/work/vault-spec.json`（额外契约字段入 `contract_fields`）及直答工单检索与沉淀要求的 `/app/work/answer.md`。

### 六条批注沉淀保真红线（直接决定 40 分实际效果与 25 分增益）

1. **区分批注类型与颜色语义，严禁混为一类**：每条批注明确标 `annot_type`（`highlight` / `underline` / `margin_note` / `handwritten_ocr` / `web_clip` / `text_excerpt` / `freetext`）、`color_or_tag`、`source_id`、`version_tag`、`page`/`location` 与原文逐字 `quote`。
2. **结构化笔记必须回链到具体批注与原文**：`structured_notes[]` 须按规范类别（`research_question` / `method` / `finding` / `reusable_insight` / `open_doubt` / `limitation`）组织，写清 `linked_annotation_ids[]`、`topic`、`tags[]`、`entities[]`、`year` 与原文短引，避免退化为无结构摘抄。
3. **知识关联必须有明确依据，严控过度连接**：`knowledge_links[]` 每条关联必须填写具体 `justification`，禁止仅因共享泛化关键词就把全部批注连成一片。
4. **跨版本与重复下载批注统一归并**：同一文献的重复副本或预印本/正式版在 `version_relationships[]` 显式归并，避免批注被版本拆散。
5. **异常文件诚实隔离不编造**：加密、损坏、空文件或无文本层扫描件记入 `exceptions[]` 与 `uncertainties`，低置信 OCR 明确标出需人工复核位置。
6. **支持多维可检索交付**：`build` 自动生成按主题/标签/实体/来源/年份可查的 `vault-index.json` 与零依赖检索脚本 `search_vault.py`。

---

## 第三步：一键审计、生成检索入口与多表交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/annot_engine.py" build \
  --spec /app/work/vault-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动校验批注类型与 5 级原话对齐、笔记-批注回链、关联依据与防过度连接、异常隔离、检索索引及严格 `output_contract` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`vault-report.md`、`annotations.csv`、`structured-notes.csv`、`knowledge-links.csv`、`file-version-inventory.csv`（六维文件/元数据/目录/重复/版本/权限台账）、`version-relationships.csv`、`operations-log.json`、`vault-index.json`、`search_vault.py`、`validation.json`。**最终回复中直接给出批注清单、结构化笔记、有依据关联、六维资料清单与跨版本归并、工单检索结果、`search_vault.py` 用法及 `/app/output/` 文件清单。**
