---
name: topic-novelty-evaluator
description: >-
  面向真实多源科研文献集与有界选题/约束场景，执行四支柱决策级选题与创新性评估：可证伪研究问题五要素拆解、已有工作多维比较矩阵（含不可直接比较说明）、五类创新边界与覆盖判定（严格区分方法/数据/迁移/结论修正/已被覆盖）、带前提状态与失败风险的条件可行性审查、反面冲突证据登记与 5 级原文回链，交付可独立复核的 topic-evaluation-report.md、prior-work-matrix.csv、novelty-and-feasibility.csv、evaluation-bundle.json、verify_evaluation.py 与 result.json。仅基于有限文献快照，不宣称全球首次/全网新颖性或已完成实体实验。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 科研选题、创新性边界与条件可行性评估引擎（Topic Novelty Evaluator v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全量语境与四支柱建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/eval_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整评估规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：多源文献与提案约束盘点并输出 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/eval_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **100% 文献来源与提案/约束文件登记**：解析 `/input/` 全部真实文件（PDF/DOCX/MD/TXT/CSV/TSV/JSON/BibTeX/XML），建立逐段 5 级原文回链索引并隔离不可读/损坏文件。
2. **全量语境与早期检查点**：优先完整注入 `/input/case.json` 契约、提案/约束场景与每篇文献摘录至 `/app/work/corpus-digest.md`（32 KB 甜点区），生成 `/app/work/source-inventory.md`、预填四支柱 `/app/work/eval-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：四支柱决策建模（可证伪问题 → 比较矩阵 → 创新边界 → 条件可行性 + 反面证据）

精读 `/app/work/corpus-digest.md`、`/app/work/source-inventory.md` 与 `/input/` 原文，基于 `/app/work/eval-spec.starter.json`（模板见 [assets/eval-spec-template.json](./assets/eval-spec-template.json)）编写 `/app/work/eval-spec.json`（额外契约字段入 `contract_fields`）及完整直答评估结论的 `/app/work/answer.md`。

### 七条选题与创新性评估保真红线（直接决定 40 分效果与 25 分增益）

1. **研究问题必须拆成 5 要素可证伪陈述**：`rq_decomposition` 须齐备 `research_object`、`key_variables`、`comparison_baseline`、`expected_claim` 与 `falsification_condition`（写清何种观测结果会证伪该设想），严禁空泛口号。
2. **100% 文献纳入/排除覆盖 + 已有工作比较矩阵含不可比说明**：`source_screening[]` 覆盖全部真实来源；`prior_work_matrix[]` 按任务、方法、数据、评价指标与核心结论逐篇对比，显式写明 `incomparability_reason` 并附 5 级原文短引 `evidence_quote`。
3. **五类创新边界精准定性，不把迁移吹成理论创新**：`novelty_type` 仅限 `method_innovation` / `data_or_resource_innovation` / `scenario_transfer` / `conclusion_revision` / `already_covered`；`coverage_verdict` 仅限 `novel_within_corpus` / `partially_covered` / `already_covered` / `unverifiable_in_corpus`，并在 `delta_boundary` 与最近已有文献逐条划清增量边界。
4. **绝不把“本批文献未见”等同于“全球尚无人研究”**：任何新颖性判断均限定在给定有限语料内（`within_corpus`），严禁宣称全球首次或已完成实体实验。
5. **条件可行性必须逐前提核查并区分事实 vs 假设**：`feasibility_assessment` 从数据、算力、实验条件、时间窗口与人员能力逐条标注 `premise_status`（`verified_from_input` / `explicit_assumption` / `blocking_constraint` / `missing_prerequisite`）、`failure_risk` 与 `mitigation`，给出带条件的 `overall_verdict`（`conditionally_feasible` / `high_risk_needs_redesign` / `infeasible_under_constraints` / `insufficient_information`）及必填 `conditions_for_success[]`，严禁只给一句“技术路线可行”。
6. **主动登记反面冲突证据与有据研究空白**：在 `conflicting_evidence[]` 登记与设想相左或给出负结果/限制条件的文献（或明确说明全语料排查未见反例及原因），在 `research_gaps[]` 将空白落到具体证据缺口。
7. **逐条原文短引 5 级自动核验**：每条 `evidence_quote` 须为真实文献连续原文，绝不臆造出处或跨文献拼接。

---

## 第三步：一键九重审计、四支柱交付与独立复核脚本生成（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/eval_engine.py" build \
  --spec /app/work/eval-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动校验 9 项核心护栏、生成独立复核 CLI 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`topic-evaluation-report.md`、`prior-work-matrix.csv`、`novelty-and-feasibility.csv`、`evaluation-bundle.json`、`verify_evaluation.py`、`validation.json`。**最终回复中直接给出可证伪问题陈述、已有工作比较矩阵、创新边界定性表、带前提与风险的条件可行性结论、反面证据与研究空白、有限语料边界声明及 `/app/output/` 文件清单。**
