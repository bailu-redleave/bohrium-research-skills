---
name: literature-screening-ranker
description: >-
  面向固定科研检索问题与候选文献快照，执行 100% 全量逐条筛选、三轴分层标签（decision/relevance/tier）、确定性加权打分与显式平局裁决、预印本/正式发表及重复导出去重归并、分歧意见夹具裁定与 5 级原文回链，交付可独立复算的 ranked-screening.json、verify_ranking.py、screening-results.csv、duplicate-and-conflict-log.csv 与 result.json。仅针对有限本地快照，不宣称实时数据库检索、全网召回或人工双盲复核。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 文献筛选、去重裁定与可解释排序引擎（Literature Screening Ranker v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全量候选与规则建模 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/rank_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整筛选与排序规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：100% 候选文献盘点、重复/分歧预扫与 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/rank_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **100% 候选条目登记与结构预检**：解析 `/input/` 全部真实文件（CSV/TSV/JSON/JSONL/BibTeX/PDF/DOCX/MD/TXT），提取每条候选文献的标题、年份、DOI、期刊、摘要与缺失元数据标志，自动扫描 DOI/近标题重复与预印本-正式版簇、分歧意见/合成重复导出夹具（如 `search09`），隔离损坏/空文件。
2. **全量语境与早期检查点**：输出含完整 `/input/case.json` 契约与全量候选摘要的 `/app/work/corpus-digest.md`（32 KB 甜点区）、启发式基线表 `/app/work/case-brief.md`、100% 预填 `/app/work/rank-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：逐条三轴标注、加权评分建模、去重归并与分歧裁定

精读 `/app/work/corpus-digest.md`、`/app/work/case-brief.md` 与 `/input/` 真实材料，基于 `/app/work/rank-spec.starter.json`（模板见 [assets/rank-spec-template.json](./assets/rank-spec-template.json)）编写 `/app/work/rank-spec.json`（额外契约字段入 `contract_fields`）及完整直答筛选决策的 `/app/work/answer.md`。

### 七条文献筛选与可解释排序保真红线（直接决定 40 分效果与 25 分增益）

1. **100% 全量逐条覆盖，零漏筛**：`/input/` 中每条真实候选文献必须出现在 `screened_records[]` 中，禁止只保留 Top-K 而丢弃排除条目。
2. **三轴正交分层标签且逻辑一致**：
   - `decision`: `include`（保留） / `maybe`（待定/人工复核队列） / `exclude`（排除）
   - `relevance`: `direct`（直接相关） / `indirect`（间接相关） / `irrelevant`（不相关）
   - `tier`: `core_evidence` / `method_reference` / `background` / `duplicate_superseded` / `excluded_noise`
   - 严禁出现 `include + irrelevant`、`include + duplicate_superseded` 或 `exclude + core_evidence` 等自相矛盾标签。
3. **确定性加权打分与显式平局裁决**：按 `scoring_weights`（如 `rq_match`、`method_population_fit`、`evidence_quality`、`recency_scope_fit`）为每条记录打 `0.0–1.0` 分；`build` 自动复算加权总分并按 `decision → 非重复 → computed_score → relevance → 元数据完整度 → year → record_id` 确定性排序，显式输出同分平局依据 `tie_break_reason`。
4. **预印本/正式版与重复导出显式归并**：在 `duplicate_resolutions[]` 登记重复簇，优先保留经同行评审的正式发表主本，将预印本/重复导出标为 `duplicate_superseded` + `duplicate_of`，杜绝同一研究双计挤占 Top-K。
5. **分歧意见与合成夹具诚实裁定**：遇到输入中的标注分歧或合成重复导出夹具（如 `search09`），在 `conflict_adjudications[]` 逐条写明各方意见、适用纳排规则与最终裁定/升级复核建议，**明确标注其为输入夹具（`is_input_fixture: true`），绝不冒充已完成人工双盲评审**。
6. **逐条原文短引与缺失元数据诚实标注**：每条记录的 `evidence_quote` 须摘自对应标题/摘要/正文连续原文（5 级自动核验）；缺摘要或缺年份记录须在 `metadata_gaps` 诚实登记并校准 `confidence`（信息不足时归入 `maybe`），严禁补造摘要或年份。
7. **有限快照边界严守**：明确声明仅基于给定有限候选快照，绝不宣称实时数据库检索（live PubMed/Scopus）、全网 100% 召回或真实人工评审共识。

---

## 第三步：一键十重审计、确定性复算与独立复核脚本交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/rank_engine.py" build \
  --spec /app/work/rank-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动执行 10 项护栏校验、确定性复算排名、写出独立验证脚本并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`screening-report.md`、`screening-results.csv`、`duplicate-and-conflict-log.csv`、`ranked-screening.json`、`verify_ranking.py`（独立复算分数与排名的 CLI）、`validation.json`。**最终回复中直接给出核心排序 Top-K 表、全量三轴筛选统计、关键纳入/排除/待定依据与原文短引、重复/预印本归并与分歧夹具裁定、有限快照边界声明及 `/app/output/` 文件清单。**
