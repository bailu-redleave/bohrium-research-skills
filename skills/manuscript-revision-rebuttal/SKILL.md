---
name: manuscript-revision-rebuttal
description: >-
  围绕指定基线稿件（materials/manuscript-baseline.md）与审稿意见清单（materials/reviewer-comments.md）执行高保真、零转义、可核对的论文返修与逐条审稿回复闭环：自动编号锚定基线段落与行号、冻结基线数值/单位/统计量/DOI 事实台账、预扫复合子要求/过度论断/跨审稿人冲突与多轮承诺信号（revision-signals.md），支持零转义多文件 === 块协议（--blocks，同名 ID 幂等覆写，免巨型 JSON 语法与 token 墙）或 JSON 计划（--plan），真改基线稿件并 100% 保真生成内联修订痕迹稿/unified diff/逐条回复信/跨审稿人冲突仲裁/上轮承诺核验台账/未到位证据清单/映射矩阵，执行 9 项双向一致性、幽灵修改拦截、受控演练防越界声明、数字单位保真与外交语气审计。不适用于从零撰写全新论文或代做真实湿实验。
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ stdlib core; optional PyMuPDF for PDF input with safe fallback"
---

# 论文返修与逐条审稿回复引擎（Manuscript Revision & Rebuttal v3.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 用零转义 `===` 块文件写详实返修计划 → `build`）**，控制在 **6–12 步**内交付；禁止手写巨型 JSON 浪费轮次与压缩回复质量！

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/revision_engine.py` **100% 纯 Python 3.9+ 标准库**（离线、首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`），原生读取 Markdown/TXT/LaTeX/DOCX/JSON/CSV，PDF 静默可选调用 `pymupdf`。决策与语气规范见 [references/domain-rules.md](./references/domain-rules.md)，块协议样例见 [assets/plan-blocks-template.txt](./assets/plan-blocks-template.txt)。

---

## 第一步：基线锚定、信号预扫与事实冻结（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/revision_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

若基线或意见命名非常规，可显式传 `--baseline /input/... --comments /input/...`。自动产出：
1. `/app/work/baseline-numbered.md`：1-based 行号与段落/章节锚点视图 + SHA-256 `baseline_version_id`。
2. `/app/work/case-brief.md` 与 **`/app/work/revision-signals.md`**：**不截断**列出全部段落与意见，并自动预扫 ① 需拆 `a/b` 的复合多子要求、② 必须真改基线的可执行意见清单、③ 基线过度论断句（`proves/universal/always` 等）行号、④ 跨审稿人主题重叠/潜在冲突、⑤ 多轮返修/上轮承诺线索、⑥ 公开 URL（严格仅作来源身份）。
3. `/app/work/baseline-facts.json`（冻结全部数字/单位/统计量/DOI）、`/app/work/plan-blocks.starter.txt`（零转义块脚手架）、`/app/work/revision-plan.starter.json` 及不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：用零转义多文件 `===` 块协议编写详实返修计划（核心提速提质）

精读 `/app/work/baseline-numbered.md`、`/app/work/revision-signals.md` 与 `/input/materials/reviewer-comments.md`（及全部配套材料）。直接写出 **1–3 个小巧的纯文本块文件**（如 `/app/work/plan_01.txt` 放 `meta` + R1，`/app/work/plan_02.txt` 放 R2/R3 + `edits`/`evidence`/`conflict`/`commitment`）：
- **零引号/换行/LaTeX 转义**，每条回复可从容写足学术论证、原文依据与具体改稿位置；
- **按 ID 幂等覆写**：后续增补或修复单条补丁只需追加小文件 `plan_fix.txt` 并一并传给 `--blocks`，无需重写前文；
- **双向引用自动同步**：在 `=== edit` 写 `comment_ids:` 或在 `=== comment` 写 `edit_ids:` 均可自动双向回填（`evidence` 同理）；若 `old_text`/`new_text` 需保留首尾空格，用 `<<<...>>>` 包裹即可。

### 六条返修保真红线（答得全 · 改得准 · 证得住 · 对得上）

1. **严守受控演练边界（绝不越界冒称）**：若输入为基线摘要与意见摘要，**只修订指定基线**；公开论文/报告 URL 仅作来源身份，绝不冒称已联网核验原审稿报告、已完成新湿实验/外部队列、原作者已改稿、编辑部已录用或整篇全文返修完成。
2. **必须真改基线，禁止“声称缺材料后躺平跳过”**：哪怕某条意见含无法补做的实验/数据要求，只要存在可在基线中执行的实质改动（澄清方法、收紧过度论断、增补局限性、统一术语/符号、标注作者确认占位），**必须用 `=== edit` 真实落盘**（`decision: partial`），不可整条搁置。
3. **答得全——拆透复合多子要求**：对 `revision-signals.md` 标出的复合意见，拆分为 `R1-C1a`、`R1-C1b` 并写 `parent_id: R1-C1`；逐条明确 `decision`（`accept | partial | decline_clarify | defer_evidence`）与 `tone`（`accept | clarify | polite_rebuttal | appeal`），回复内容详实切题。
4. **改得准——零幽灵修改（精确/归一化锚点 + 整稿直通）**：优先用 `=== edit`（`replace_exact` / `insert_after` / `insert_before` / `delete_exact` / `append_to_section`，支持空白/引号归一化与 `para_id`/`section`）；大段结构改写也可直接写出 `/app/work/revised-manuscript.md`（可选行尾加 `<!-- [R1-C1a] -->` 自动按条归因并剥离）并在 `=== meta` 设 `revised_manuscript_file: revised-manuscript.md`。**凡 `accept` 或声称已修改条目，必绑 `>= 1` 条真实落盘改动。**
5. **证得住——未到位证据三分类**：所有需补实验、补数据、补文献或作者确认项写入 `=== evidence`，严格标注 `available_in_materials` / `pending_author_data` / `cannot_complete_in_exercise` 及替代缓解说明（`mitigation`）。
6. **事实保真、外交语气与多轮承诺一致**：冻结基线全部数字、单位、统计量与 DOI（确需修改须填 `fact_change_justification`）；礼貌专业反驳（`polite_rebuttal`）禁用冒犯词或保证录用；跨审稿人冲突写 `=== conflict`；多轮返修的上轮承诺写 `=== commitment`（附 `verify_phrase:` 由引擎自动核验仍在修订稿中成立）。

---

## 第三步：一键打补丁、100% 痕迹保真与 9 项双向审计（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/revision_engine.py" build \
  --blocks /app/work/plan_01.txt /app/work/plan_02.txt \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

（同样兼容 `--plan /app/work/revision-plan.json` 及可选 `--answers` 填充动态合约字段。）默认非阻断收敛（`rc=0`，严格拦截加 `--strict`），自动执行 **9 项双向审计**（补丁命中与改后重验、意见 100% 覆盖、零幽灵/孤儿修改、防躺平跳过、越界声明拦截、数字/单位/DOI 冻结保真、外交语气、上轮承诺 `verify_phrase` 实查、`output_contract` 严格适配并清 `.checkpoint_sha`），产出 `/app/output/` 全套可编辑交付物：
- `revised-manuscript.md`、`tracked-changes-manuscript.md`（**100% 保证每条已落盘补丁均带 `[E##/R#-C#]` 内联痕迹，同段链式改写绝不漏显**）、`manuscript.diff`、`response-to-reviewers.md`（含决策总表、逐条 `Before → After` 改后行号定位、跨审稿人冲突仲裁与上轮承诺核验台账）、`revision-matrix.csv`、`missing-evidence-checklist.md`、`evidence-checklist.csv`、`preserved-facts-audit.json`、`validation.json`、`result.json`。

若 `validation.json` 报 `anchor_not_found`、`phantom_edits`、`overclaim` 或 `broken_prior_commitments`，追加一个小修复块 `plan_fix.txt` 重跑 `build` 一次即可。最终回复直陈版本边界、决策汇总表、核心改动改后行号、未到位证据清单、审计得分卡及 `/app/output/` 文件清单。

---

## 异常处理原则

- **锚点重复命中（`ambiguous_count > 1`）**：拉长 `old_text` 上下文或加 `occurrence: 2` 追加修复块重跑。
- **意见有误或互相冲突**：用 `decline_clarify` + `polite_rebuttal` 援引基线/材料证据礼貌说明，冲突记入 `=== conflict` 并标作者确认项。
- **基线缺章节或意见为空**：记入 `uncertainties.source_gap`，完成其余可读条目并诚实输出 `partial` / `insufficient_evidence`，绝不捏造全文。
