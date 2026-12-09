---
name: semantic-file-retriever
description: >-
  面向含多目录、改名副本、修订版本、行政版本说明与扫描件的真实科研资料库，执行跨文件语义/同义检索、章节与物理/印刷页码精确定位、年份/项目/类型/版本硬过滤约束执行、六维文件治理台账（类型/元数据/目录层级/权限/重复组/版本）与逐句 5 级原文回链，交付可独立复跑的 file-index.json、search_files.py、operations-log.json 与 result.json。不适用于开放网络文献检索、论文全文精读或语言润色。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 科研文件语义检索、章节定位与硬过滤引擎（Semantic File Retriever v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全量语境与定位建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/search_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整过滤与定位规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：六维盘点文件、建章节/页码索引并输出 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/search_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **六维文件治理与版本体检**：扫描 `/input/` 全部真实文件，记录文件类型、目录层级、八进制权限、SHA-256、完全重复簇、近标题版本/别名簇、项目编号与损坏/加密/无文本层扫描件，并按章节、物理页码、印刷页码线索与段落首句切分索引至 `/app/work/material-index.json`。
2. **全量语境摘要与早期检查点**：输出含完整 `/input/case.json` 契约与全量文档正文的 `/app/work/corpus-digest.md`（32 KB 甜点区）、候选检索排序 `/app/work/case-brief.md`、预填 `/app/work/search-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：跨文件语义对齐、硬过滤执行与章节级回链建模

精读 `/app/work/corpus-digest.md`、`/app/work/case-brief.md` 与 `/input/` 真实文件（含行政版本说明、别名与工单检索问题，严禁编造外部 PDF/Zotero 记录），基于 `/app/work/search-spec.starter.json`（样例见 [assets/search-spec-template.json](./assets/search-spec-template.json)）编写 `/app/work/search-spec.json`（额外契约字段入 `contract_fields`）及直答工单检索问题的 `/app/work/answer.md`。

### 六条语义检索与定位保真红线（直接决定 40 分实际效果与 25 分增益）

1. **跨文件语义与同义/缩写检索，不退化为文件名搜索**：在 `query_expansion_terms[]` 记录同义词、缩写、中英双语映射并在 `semantic_match_reason` 写清语义命中依据。
2. **精确落到章节 + 页码 + 段落首句 + 原文短引**：每条命中必须给出 `source_id`、`version_tag`、`section`、`physical_page`/`printed_page`、`paragraph_id`、`first_sentence` 与连续逐字 `quote`，绝不只返回整篇文件名。
3. **硬过滤约束严格执行，绝不暗中放宽**：年份、项目编号、文件类型、实验批次、版本、权限等条件写入 `hard_filters` 且设 `filters_strictly_enforced: true`；若无满足约束的结果，诚实标 `query_status: "no_match_under_constraints"` 并在 `constraint_failure_note` 写明哪个条件不满足。
4. **重复副本与旧版本去重不重复计证**：通过 SHA-256 与行政版本说明区分主本、副本与旧版本，在 `duplicate_and_version_map[]` 显式登记，避免把副本和旧版当成独立多源证据。
5. **不可读 / 扫描件 / 权限异常诚实隔离**：空文件、损坏、加密或无文本层 PDF 记入 `exceptions[]` 与 `uncertainties`，绝不补造内容。
6. **四级检索状态枚举**：`query_status` 仅限 `matched` / `partial_match` / `no_match_under_constraints` / `insufficient_evidence`。

---

## 第三步：一键审计、生成独立检索脚本与多表交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/search_engine.py" build \
  --spec /app/work/search-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动校验问题全覆盖、硬过滤零违规、章节级坐标、5 级原话对齐、空结果诚实守卫、异常隔离与严格 `output_contract` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`retrieval-report.md`、`retrieval-hits.csv`、`file-version-inventory.csv`（六维台账）、`file-index.json`、`operations-log.json`、`search_files.py`（独立复跑检索 CLI）、`validation.json`。**最终回复中直接给出逐题章节级命中定位与原话、硬过滤核对结果、六维文件/版本/去重清单、不可读异常及 `/app/output/` 文件清单。**
