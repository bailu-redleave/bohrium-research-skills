---
name: ai-feature-context-judge
description: Contextual AI-feature editing judgment engine for Chinese/English scientific Word manuscripts (`ai-53cb5f80`). Natively reads `.docx` paragraphs, tables, `<w:highlight>` spans, `word/comments.xml` native comments, and `input.json` `candidate_groups[]`; separates surface pattern hits from genuine editing problems; protects definitions, method sequences, evidence limits, and conclusion boundaries; enforces strict binary verdicts (`应修改` / `应保留`), zero text rewriting, and unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`).
---

# 科研写作｜AI 特征语境判别引擎 (`ai-feature-context-judge` v1.0.0)

对确定性脚本已定位的疑似 AI 表达候选进行语境化编辑判别——将“形式触发”与“真正构成编辑问题”严格区分，保护承担定义、方法顺序、证据限定与结论边界的正常学术表达，按统一外层字段输出逐候选严格二元结论（`应修改` / `应保留`），绝不改写原文或扩大候选范围。

## 快速两步工作流

### 第一步：解析 Word 正文、高亮、原生批注与分组候选 (`init`)

```bash
python3 /skills/weekly-skill/scripts/docx_candidate_judge.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

（若输入入口为 `/input/input.json`，引擎会自动回退读取。）阅读 `/app/work/corpus-digest.md` 与 `/app/work/candidates-inventory.json`，完整核对 Word 正文、表格、`<w:highlight>` 高亮范围、`word/comments.xml` 原生批注、作者编辑范围/锁定要求，以及 `candidate_groups[]`（同组多处序数高亮合并为一个候选编号，仅输出一次判断）。

### 第二步：逐候选语境判别与护栏核验 (`build`)

编辑 `/app/work/judge-spec.starter.json` -> `/app/work/judge-spec.json`：
- **`expected_candidate_ids[]`**: 严格锁定输入清单中的全部候选编号（不遗漏、不新增未列候选）。
- **`judgments[]`**: 每项候选必须完整提供：
  - `candidate_id`（分组序数只输出 1 条，标注 `is_grouped_candidate: true`），
  - `observed_feature`（用普通语言描述观察到的表达特征，不把形式触发等同正式命中），
  - **`verdict`**: 仅限二选一 **`"应修改"`** 或 **`"应保留"`**，
  - `contextual_function`（具体说明承担的学术语境功能或无信息包装属性），
  - `traceable_evidence`（原文逐字短引及段落/批注位置），
  - `handling_direction`（保留理由或修改方向；**严禁填写改写后的替代正文**）。
- **`uncertainties[]`**: 诚实记录缺项、边界模糊或材料冲突，绝不补造事实。

运行严格核验并生成最终交付物：

```bash
python3 /skills/weekly-skill/scripts/docx_candidate_judge.py build \
  --spec /app/work/judge-spec.json \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

修复所有 `--strict` 报错直至 `validation.json` 为 `PASS`。

## 五条不可违背的语境判别红线

1. **形式触发 ≠ 应修改**：段内枚举（如 `其一…其五`、`第一…第六`）、对比限定、因果边界、定义句与方法步骤即使触发脚本形式，只要承担真实学术功能就判 **`应保留`**。
2. **仅判别、不改写、不扩围**：绝不改写原文正文，绝不超出给定候选清单新增或删除编号。
3. **分组候选只判一次**：严格按 `input.json` 的 `candidate_groups[]` 将同段多处高亮合并为单一候选编号判断。
4. **严格二元结论与可回查依据**：`verdict` 仅限 `应修改`/`应保留`，每条须绑定原文语境功能与可回查短引。
5. **统一外层契约**：输出 `/app/output/result.json`（含 `case_id`、`result`、`evidence`、`status`、`uncertainties`），`result.judgments` 保留完整逐候选判断。

## `/app/output/` 交付清单

- `result.json`、`judgment-report.md`、`judgments.csv`、`validation.json`、`verify_context_judgment.py`
