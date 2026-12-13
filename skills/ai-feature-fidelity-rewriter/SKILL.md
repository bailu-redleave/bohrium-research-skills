---
name: ai-feature-fidelity-rewriter
description: Fidelity-preserving academic paragraph rewrite engine for Chinese/English scientific Word manuscripts (`ai-e194e609`). Natively reads `.docx` paragraphs, tables, yellow `<w:highlight>` anchors, `word/comments.xml` comments, and `case_specific_instruction`; enforces localized rewrites ONLY on authorized numbered targets (`E01-E08`), supports `keep_as_is` when already clear, verifies 100pct literal numeric, citation, locked-term, and research-status preservation, and emits unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`).
---

# 科研写作｜AI 特征保真改写引擎 (`ai-feature-fidelity-rewriter` v2.0.0)

对已圈定的局部科研段落（如 `E01–E08`）执行可直接替换原文的高保真去 AI 味改写——重组句内信息、压实无效重复、把抽象表态落到具体命题，同时 100% 锁死原有事实、数值、引文、锁定术语、条件限定与研究阶段（绝不把计划/假设/示例写成已完成研究，绝不改动未编号段落）。

## 快速两步工作流

### 第一步：解析 Word 原稿、批注、黄色高亮与目标编号 (`init`)

```bash
python3 /skills/weekly-skill/scripts/fidelity_rewrite_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

阅读 `/app/work/corpus-digest.md` 与 `/app/work/targets-inventory.json`。全篇用于理解上下文，**仅编号段落（如 `E01–E08`）为合法编辑范围**，黄色高亮与批注定位具体问题；注意读取 `case_specific_instruction`（例如 C01 的 `E01` 若原句已清楚，可保留原句并说明理由或作等义轻改）。

### 第二步：逐段编写替换稿与保真核对表 (`build`)

编辑 `/app/work/rewrite-spec.starter.json` -> `/app/work/rewrite-spec.json`：
- **`expected_target_ids[]`**: 锁定全部合法编辑编号（如 `E01–E08`），绝不漏改也不触碰未编号段落。
- **`rewrites[]`**: 每条包含：
  - `target_id`、`action`（`"rewrite"` 或 `"keep_as_is"`），
  - `original_text`（该编号段落原文）与 `replacement_text`（可直接回填替换原文的成稿），
  - `locked_terms[]`（需原样保留的专业术语或锁定短语），
  - `edit_rationale`（说明结构重组/去重/保留的依据），
  - `fidelity_checklist`（事实与数值、引文归属、论断力度、研究阶段未升级、条件边界五项核对）。
- **`uncertainties[]`**: 诚实记录信息缺口或需作者确认点。

运行保真护栏校验并导出统一契约产物：

```bash
python3 /skills/weekly-skill/scripts/fidelity_rewrite_engine.py build \
  --spec /app/work/rewrite-spec.json \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
```

默认非阻断收敛（`rc=0`，问题写入 `/app/output/validation.json` 供定点修正后重跑至 `PASS`）。

## 五条不可违背的保真改写红线

1. **零数值/引文/锁定术语损失**：引擎确定性核对 `check_literal_numbers_preserved`、引文编号/作者年份与 `locked_terms[]`，任何漏改或篡改立即阻断。
2. **严禁升级研究阶段或论断力度**：计划（拟开展/将评估）、假设、解释或示例绝不可改写成“已完成/已证实”。
3. **严守编辑范围**：仅输出并修改授权编号段落，未编号上下文段落绝对不改。
4. **真改善而非换近义词**：若原句已清晰（如 C01 `E01`），诚实选择 `keep_as_is` 并说明理由；需要改写时压实空泛包装并保留全部必要分项与限定条件。
5. **统一外层契约**：输出 `/app/output/result.json`（含 `case_id`、`result`、`evidence`、`status`、`uncertainties`），`result.rewrites` 保存完整逐段替换稿与保真核对表。

## `/app/output/` 交付清单

- `result.json`、`rewrite-report.md`、`rewrites.csv`、`validation.json`、`verify_fidelity_rewrite.py`
