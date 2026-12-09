---
name: systematic-review-pipeline
description: >-
  面向真实多源科研文献快照，执行可独立复跑的五环节 PRISMA 级系统性文献综述流水线：结构化布尔检索式与条款意图、版本化优先纳排条款（IC/EC）、100% 题录/全文两轮筛选留痕与 PRISMA 计数守恒核算、纳入文献多维质量评价量表（附原文定位与综合影响说明）、[EV-xx] 反向回链证据表与冲突/研究空白综合，交付可独立验证的 systematic-review-report.md、two-stage-screening-log.csv、quality-appraisal-table.csv、evidence-table.csv、prisma-bundle.json、verify_prisma.py 与 result.json。仅针对有限快照与前瞻检索协议，不宣称全网检索覆盖或已完成实体实验。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# PRISMA 系统性文献综述与两轮筛选复核引擎（Systematic Review Pipeline v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全量语境与五环节建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/prisma_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整 PRISMA 与量表规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：全量候选记录盘点、重复探测与 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/prisma_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **100% 候选文献与重复/全文状态体检**：解析 `/input/` 全部真实文件，标记 DOI/近标题重复对与全文可得状态，建立 5 级原文回链索引并隔离不可读文件。
2. **全量语境与早期检查点**：输出含完整 `/input/case.json` 契约与全量记录摘录的 `/app/work/corpus-digest.md`（32 KB 甜点区）、`/app/work/screening-queue.md`、五环节预填 `/app/work/prisma-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：五环节系统综述建模（检索式 → 条款化纳排 → 两轮筛选 → 质量评价 → 证据综合）

精读 `/app/work/corpus-digest.md`、`/app/work/screening-queue.md` 与 `/input/` 原文，基于 `/app/work/prisma-spec.starter.json`（模板见 [assets/prisma-spec-template.json](./assets/prisma-spec-template.json)）编写 `/app/work/prisma-spec.json`（额外契约字段入 `contract_fields`）及完整系统综述结论 `/app/work/answer.md`。

### 七条 PRISMA 系统性文献综述保真红线（直接决定 40 分效果与 25 分增益）

1. **可执行布尔检索式（绝不退化为关键词串）**：`search_protocol` 须含结构化研究问题（PICO/SPIDER）、显式 `AND`/`OR` 布尔检索式、数据库、检索字段、同义词/受控词、时间与语言范围以及逐段 `clause_intents[]`。
2. **先置版本化条款纳排标准（绝不中途暗中放宽）**：`eligibility_criteria` 须定义带 `clause_id` 与 `priority` 的 `IC1..ICn`/`EC1..ECn` 以及 `conflict_resolution_rule`。
3. **100% 两轮筛选留痕 + PRISMA 计数精确守恒**：每条记录须走完 `two_stage_screening[]`（题录初筛 + 全文复筛），每条排除记录必写有效 `exclusion_clause_id` 与理由；`build` 自动核算并锁定 PRISMA 四步守恒等式（`identified - dup == stage1`，`stage1 - exc1 == stage2`，`stage2 - exc2 == included_final`）。
4. **纳入研究 100% 多维质量评价（严禁只写一句“质量较高”）**：`quality_appraisals[]` 覆盖每一篇 `included_final` 文献，至少评判 3 个显式维度（设计效度、偏倚风险、测量严谨度、报告完整度），附原文定位、5 级逐字 `evidence_quote`、`overall_grade`（`high`/`moderate`/`low`/`critical_concern`）及 `impact_on_synthesis`。
5. **证据表 5 级原文回链 + 综合论断逐条引用 `[EV-xx]`**：`synthesis_claims[]` 每条综合结论必须显式绑定已核验 `[EV-xx]` 且结合质量等级校准结论稳健性。
6. **冲突证据与有据研究空白并列交付**：显式记录 `conflicts[]` 与 `research_gaps[]`，绝不抹平相反结论或用套话收尾。
7. **有限语料与前瞻协议诚实边界**：明确说明实际筛选仅基于本地有限快照，不宣称全库 100% 实时检索覆盖或已完成实体实验。

---

## 第三步：一键九重 PRISMA 审计与独立复算脚本交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/prisma_engine.py" build \
  --spec /app/work/prisma-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动执行 9 重 PRISMA 护栏、生成独立验证 CLI `verify_prisma.py` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`systematic-review-report.md`、`two-stage-screening-log.csv`、`quality-appraisal-table.csv`、`evidence-table.csv`、`prisma-bundle.json`、`verify_prisma.py`、`validation.json`。**最终回复中直接给出结构化布尔检索式、PRISMA 两轮计数漏斗、纳入/排除条款表、多维质量评价等级与综合影响、带 `[EV-xx]` 回链的综合结论、冲突/空白、有限语料边界及 `/app/output/` 文件清单。**
