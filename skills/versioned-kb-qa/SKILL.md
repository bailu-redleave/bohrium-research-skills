---
name: versioned-kb-qa
description: >-
  面向含多版本、重复副本、别名与行政版本记录的真实科研资料库，执行带精确文件版本、SHA-256 哈希与段落坐标引用的多文件科研知识库问答与证据回链：自动盘点文件/版本/重复/不可读异常，输出完整未截断语境与候选证据排序，强制每条回答逐句绑定 5 级无损原文短引与版本号，对知识库确无依据的问题诚实拒答（insufficient_evidence）并说明缺口，对跨版本冲突双锚并列且指明权威版本，交付可独立复核的 citations-matrix.csv、kb-index.json 与 result.json。不适用于脱离知识库的自由闲聊、全文翻译或论文润色。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 带版本与段落引用的科研知识库问答引擎（Versioned KB Q&A v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全量语境与版本核对 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/kb_qa_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整版本冲突与拒答规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：全量盘点文件版本、哈希与段落索引（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/kb_qa_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **六要素文件与版本体检**：扫描 `/input/` 全部真实文件，计算 SHA-256、识别完全重复簇、近标题版本/别名簇及损坏/加密/无文本层扫描件，切分带 `(source_id, version_tag, sha256_prefix, paragraph_id, page)` 坐标的段落索引至 `/app/work/material-index.json`。
2. **全量语境摘要与早期检查点**：输出含完整 `/input/case.json` 契约与全量文档正文的 `/app/work/corpus-digest.md`、问题候选检索排序 `/app/work/case-brief.md`、预填 `/app/work/qa-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：带版本与段落坐标的问答建模

精读 `/app/work/corpus-digest.md`、`/app/work/case-brief.md` 与 `/input/` 真实材料（含行政版本说明、别名与元数据，严禁凭文件名猜测或虚构未提供的外部记录），基于 `/app/work/qa-spec.starter.json`（样例见 [assets/qa-spec-template.json](./assets/qa-spec-template.json)）编写 `/app/work/qa-spec.json`（额外契约字段入 `contract_fields`）与直答全部工单问题的 `/app/work/answer.md`。

### 六条知识库问答保真红线（直接决定 40 分实际效果与 25 分增益）

1. **逐句绑定文件 + 版本号 + 段落坐标**：`answers[].citations[]` 必须同时给出精确 `source_id`、`version_tag`、`paragraph_id`、`location` 与连续原文短引 `quote`，绝不出现“答案通顺但版本/段落对不上”。
2. **敢说“知识库没有依据”并写清缺什么**：若输入知识库确实未包含回答所需依据，必须设 `answer_status: "insufficient_evidence"` 并在 `missing_evidence_note` 写明缺失字段/文件，**严禁靠通识猜测凑答案**。
3. **跨版本冲突双锚并列且指明权威版本**：旧预印本/草稿与正式版/修订版结论或数值冲突时，设 `answer_status: "conflicting_versions"` 或在 `version_conflicts[]` 并列 `version_a` 与 `version_b` 的版本号与原文短引，写清哪一版为当前权威依据及行政版本说明出处。
4. **重复下载去重不重复计证**：SHA-256 完全重复或别名副本记录入 `duplicate_and_version_map[]`，引用优先指向规范主本。
5. **不可读 / 扫描件诚实隔离**：损坏、空文件、加密或无文本层 PDF 记入 `exceptions[]` 与 `uncertainties`，绝不编造其内容。
6. **四级状态枚举清晰**：`answer_status` 仅限 `answered` / `partially_answered` / `conflicting_versions` / `insufficient_evidence`。

---

## 第三步：一键审计与多格式可复核交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/kb_qa_engine.py" build \
  --spec /app/work/qa-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动校验问题全覆盖、5 级原话对齐、版本号完备、诚实拒答守卫、跨版本冲突双锚、异常隔离与严格 `output_contract` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`kb-qa-report.md`、`citations-matrix.csv`、`file-version-inventory.csv`（含文件类型/元数据/目录层级/重复组/版本/权限六维）、`kb-index.json`、`operations-log.json`、`search_kb.py`、`validation.json`。**最终回复中直接给出带版本号与段落坐标的逐题答案、六维资料清单摘要、版本冲突/去重说明、知识库缺口拒答说明及 `/app/output/` 文件清单。**
