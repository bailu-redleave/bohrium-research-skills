---
name: manuscript-revision-rebuttal
description: >-
  围绕指定基线稿件（如 materials/manuscript-baseline.md）与审稿意见清单（如 materials/reviewer-comments.md）执行可核对的论文返修与逐条审稿回复闭环：自动编号锚定基线段落与行号、冻结基线数值/单位/统计量/DOI 事实台账、拆解审稿意见与复合多子要求、通过精确原文锚点补丁真改基线稿件、自动重算改后行号与章节定位并生成修订稿/内联修订痕迹稿/unified diff/逐条回复信/未到位证据清单/映射矩阵，执行 8 项双向一致性、幽灵修改拦截、受控演练防越界声明、数字单位保真与语气外交审计。不适用于从零撰写全新论文或代做真实湿实验。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core; optional PyMuPDF for PDF input with safe fallback"
---

# 论文返修与逐条审稿回复引擎（Manuscript Revision & Rebuttal v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 拆条与补丁建模 → `build`）**，控制在 **8–14 步**内完成交付；stdout 仅输出 25–40 行摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/revision_engine.py` 仅依赖 Python 3.9+ 标准库（纯离线、首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`），原生读取 Markdown/TXT/LaTeX/DOCX/JSON/CSV，PDF 自动静默调用可选 `pymupdf`。语气矩阵与决策规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：基线锚定、意见拆解与事实冻结（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/revision_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

若基线或意见文件命名非常规，可显式传 `--baseline /input/... --comments /input/...`。该命令自动完成：
1. **基线版本指纹与行号视图**：定位基线稿件（优先 `materials/manuscript-baseline.md`），计算 SHA-256 与 `baseline_version_id`，生成带 1-based 行号的 `/app/work/baseline-numbered.md` 与段落/章节映射。
2. **审稿意见解析与复合子要求预警**：解析审稿人意见（优先 `materials/reviewer-comments.md`），自动标记类型（`method/data/writing/citation/figure_table/scope/format/ethics`）、严重度（`major/minor/editorial`）、可执行性（`text_editable_now / mixed_edit_and_pending_evidence / needs_new_evidence_or_experiment`）与**多子要求复合提示（`compound_hint`）**。
3. **基线事实冻结与早期检查点**：提取全部数值 token、数值+单位对、统计量（`p/n/R²/CI`）、DOI 与引用标记至 `/app/work/baseline-facts.json`；写出 `/app/work/case-brief.md`、预填 `/app/work/revision-plan.starter.json` 与**不覆盖式早期 `partial` 检查点** `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：细化子要求、编写精确补丁与回复信计划

通读 `/app/work/baseline-numbered.md` 与 `/input/materials/reviewer-comments.md`（及全部配套材料），基于 `/app/work/revision-plan.starter.json`（样例见 [assets/revision-plan-template.json](./assets/revision-plan-template.json)）写出 `/app/work/revision-plan.json`。

### 六条返修保真红线（答得全 · 改得准 · 证得住 · 对得上）

1. **受控演练边界严守（严禁越界冒称）**：若材料为基线摘要与意见摘要，**只修订指定基线**；公开论文/报告链接仅作来源身份，不代表已联网核验原评审全文。**严禁冒称**已完成新湿实验、真实补测数据、逐字审稿报告全文、原作者已改稿、编辑部已接收或整篇全文返修完成。
2. **必须真改基线，禁止“声明缺材料后躺平跳过”**：即使某条意见包含无法现场补做的实验/队列要求，只要其中存在**可在基线中执行的实质修改**（如澄清方法细节、收紧过度论断、补充局限性、修正术语/结构/表格说明、标注待补证据占位），**必须通过 `edits[]` 真实写入修订稿**（`decision: "partial"`），而非整条跳过。
3. **答得全——拆透复合多子要求**：对 `compound_hint: true` 的长意见，拆分为 `R1-C1a`、`R1-C1b` 等子条目并设 `parent_id: "R1-C1"`；逐条明确 `decision`（`accept | partial | decline_clarify | defer_evidence`）与 `tone`（`accept | clarify | polite_rebuttal | appeal`），拒绝笼统致谢或只答一半。
4. **改得准——零幽灵修改（支持多级锚点与整稿直通）**：优先用 `edits[]`（`replace_exact` / `insert_after` / `insert_before` / `delete_exact` / `append_to_section`，支持 `old_text` 空白/引号归一化匹配与 `para_id`/`section` 定位）；若需大段结构性改写，也可先写出 `/app/work/revised-manuscript.md` 并在计划中填 `revised_manuscript_file`，由 `build` 自动提取确定性差分并重算全部改后行号与 `Before → After` 引文（零内部告警泄露进回复信）。**凡 `decision="accept"` 或回复声称“已修改”的条目，必绑 `>= 1` 条落盘改动。**
5. **证得住——未到位证据三分类**：凡涉及补实验、补数据、外部验证、补文献或作者确认的需求，均须登记到 `evidence_items[]`，严格分为 `available_in_materials`（材料已有依据）、`pending_author_data`（待作者提供内部数据/确认）与 `cannot_complete_in_exercise`（受控演练无法完成），并附替代缓解方案（`mitigation`）。
6. **事实保真与外交语气**：保留基线全部真实数字、单位、统计量与 DOI；确需修正基线数字时必须填写 `fact_change_justification`。不同意审稿意见时使用**克制、礼貌、基于证据**的语气（`polite_rebuttal`），严禁冒犯性措辞或无依据保证录用；两位审稿人意见冲突时写入 `cross_reviewer_conflicts[]` 说明仲裁依据。

---

## 第三步：一键打补丁、生成回复信与 8 项双向审计（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/revision_engine.py" build \
  --plan /app/work/revision-plan.json \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，异常写入 `warnings` 与 `validation.json`；严格拦截加 `--strict`）。自动完成：
- **8 项双向一致性审计**：① 补丁精确命中与改后重验；② 审稿意见 100% 覆盖（支持 `parent_id` 拆分）；③ **零幽灵修改 & 零孤儿补丁**；④ 防躺平跳过可执行修改警告；⑤ **受控演练越界声明拦截**；⑥ 基线数字/单位/DOI 冻结保真校验；⑦ 冒犯语气与过度承诺检测；⑧ `output_contract` 严格适配（`case_id`/`deliverable`/`preserved_facts`/`evidence_map`/`change_log`）并清除 `.checkpoint_sha`。
- **完整交付物（`/app/output/`）**：`revised-manuscript.md`、`tracked-changes-manuscript.md`（内联 `~~删~~ {++增++} [E01/R1-C1a]`）、`manuscript.diff`、`response-to-reviewers.md`、`revision-matrix.csv`、`missing-evidence-checklist.md`、`evidence-checklist.csv`、`preserved-facts-audit.json`、`validation.json`、`result.json`。

若 `validation.json` 报告 `anchor_not_found`、`phantom_edits`、`overclaim` 或 `unjustified_removed_numbers`，修正 `revision-plan.json` 后重跑 `build` 一次即可。**最终回复给出：版本与边界说明、决策汇总表、核心修改定位摘要、未到位证据清单、审计得分卡及 `/app/output/` 清单。**

---

## 异常处理原则

- **锚点重复命中（`ambiguous_count > 1`）**：拉长 `old_text` 上下文或显式指定 `occurrence: 2` 后重跑。
- **审稿意见本身有误或互相冲突**：采用 `decline_clarify` + `polite_rebuttal`，引用基线原文或材料证据礼貌说明，冲突意见登记 `cross_reviewer_conflicts[]` 并保留作者确认项。
- **缺少基线章节或意见文件为空**：记入 `uncertainties.source_gap`，完成其余可读条目并诚实输出 `partial` / `insufficient_evidence`，绝不凭空补写原稿全文。
