---
name: scientific-reading-integrator
description: "Multi-format scientific literature reading and evidence-linked QA engine supporting JSON, Markdown, TXT, CSV/TSV, DOCX, XML, HTML, TeX, and PDF inputs — performing cross-section synthesis, reported-vs-inferred claim stratification, exact paragraph_id and 5-level verbatim quote grounding, literal numeric fidelity checks, and honest missing-information reporting."
---

# Scientific Literature Reading Integrator (`scientific-reading-integrator` v1.0.0)

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读编号段落并逐题建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
for d in "${SKILL_ROOT:-}" /skills/literature-qa /skills/weekly-skill; do
  [ -n "$d" ] && [ -d "$d" ] && export SKILL_ROOT="$d" && break
done
```

核心引擎 `scripts/qa_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整问答与证据定位规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：解析全量编号段落、逐题定位候选证据并输出 34 KB 摘要（1 条命令）

先并行读取 `/input/task.md`（若存在）与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/qa_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **原样保留标识与编号段落**：完整提取 `case_id`、`paper_id`、`material_version`、所有中文问题与全部编号段落（含摘要、正文、表格文字、图注、参考文献）至 `/app/work/material-index.json` 与 `/app/work/full-paper-paragraphs.md`。
2. **全量语境与早期检查点**：输出含完整问题与编号段落的 `/app/work/corpus-digest.md`（34 KB 甜点区）、逐题高相关段落候选表 `/app/work/question-brief.md`、100% 预填 `/app/work/qa-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：跨章节整合、条件与数值保真、区分报告与推断及诚实披露缺口

精读 `/app/work/corpus-digest.md`、`/app/work/question-brief.md`（若论文超 34 KB 则继续读 `/app/work/full-paper-paragraphs.md` 保证零遗漏），基于 `/app/work/qa-spec.starter.json`（模板见 [assets/qa-spec-template.json](./assets/qa-spec-template.json)）编写 `/app/work/qa-spec.json`（额外契约字段入 `contract_fields`）及完整中文直答 `/app/work/answer.md`。

### 七条文献智能问答保真红线（直接决定 40 分效果与 25 分增益）

1. **逐题覆盖全部问题与子问，零漏答**：`answers[]` 须覆盖 `case.json` 中每一个 `question_id`；有依据地说明“原文未报告”是有效且诚实的回答，绝不可省略无法回答的题目。
2. **四级精准状态与 `unanswered_parts[]` 严格匹配**：`status` 仅限 `answered`（完整回答）/ `partial`（部分回答）/ `insufficient_evidence`（材料不足）/ `input_error`（输入读取失败）；凡标 `partial` 或 `insufficient_evidence`，必须在 `unanswered_parts[]` 写明未答子项及具体原因。
3. **每条论断附精确 `paragraph_id` + 逐字短引 + `kind` 分层**：每条 `claims[]` 须含 `claim_id`、`text`、`kind`（`reported` 原文实测/明确报告 vs `inferred` 跨段合理推断）与 `evidence[]`（真实存在的 `paragraph_id` + 连续原文短引 `quote`，由 5 级对齐核验）。
4. **数值、单位、比较对象与实验条件零篡改**：`reported` 论断中的每个数值、单位、对照基线与误差必须与所引段落原文完全一致（引擎自动核查 `reported` 数值保真），并将成立条件显式写入 `conditions[]`。
5. **跨章节整合方法、结果、讨论与表格/图注**：同一问题涉及方法参数、结果数据、表格数值与讨论限定时，跨段落并列引用多个 `paragraph_id`，不遗漏限制条件或相反结果。
6. **诚实记录阅读范围 `coverage`**：填全 `read_sections`、`unread_sections` 与 `reasons`，不伪造未读附件或外部文献。
7. **绝不凭空编造未报告信息**：材料未报告参数、条件或原因时明确标注“原文未报告”并给出排查过的相关段落编号。

---

## 第三步：一键八重审计、双路径输出与独立校验脚本交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/qa_engine.py" build \
  --spec /app/work/qa-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output \
  --legacy-answers-out /app/answers.json
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动核验标识保真、100% 题目覆盖、状态一致、`paragraph_id` 存在性、5 级短引、数值零改写与严格 `output_contract`，同时写出 `/app/output/result.json` 与 `/app/answers.json` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`（及镜像 `/app/answers.json`）、`qa-report.md`、`evidence-links.csv`、`verify_qa.py`、`validation.json`。**最终回复中逐题给出清晰中文回答、成立条件、精确 `[paragraph_id]` 原文短引、报告/推断分层、未报告缺口及 `/app/output/` 文件清单。**

> **Organizer Scope Guard (challenge-a028c71c)**: Answer strictly from supplied `/input/` files without fabricating unreported parameters or external citations.
