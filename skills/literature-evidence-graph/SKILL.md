---
name: literature-evidence-graph
description: 从两篇或多篇（含增量新增或已有图谱更新）科研论文材料（支持含 JATS 段落 ID 的 JSON、摘要/表格/图注、JATS XML、Markdown/文本与 PDF）构建可回查的证据知识图谱；执行高覆盖科研实体（研究者/论文/材料/方法/任务/指标/结果/样品/条件）与有向关系抽取、作者自述/转述/推测区分、跨篇别名对齐与同名冲突处置、来源与位置绑定、N 篇增量合并、跨篇冲突审计、图谱导出（GraphML/Markdown/SVG/PNG）及至少三个真实证据查询；也用于核验已有图谱的原文引文、对齐决策与查询重放一致性。不适用于仅需单篇摘要、普通翻译、文献计量共现绘图或无需可回查图谱的一般问答。
---

# 文献证据知识图谱（Literature Evidence Graph v4.0）

用 **2 条核心命令（`init` → 深度科研建模写 `kg-spec.json` 与 `answer.md` → `build`）** 构建**高覆盖、深推理、强核验、直接回答全部任务问题**的多篇科研证据知识图谱。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心流程仅需 Python 3.9+ 标准库（完全离线）；可选 PyMuPDF/Matplotlib 渲染 PNG、PyMuPDF/pypdf 解析 PDF。规则细节见 `references/method.md`、`references/annotation-guide.md`、`references/usage.md`、`assets/graph-schema.json`、`assets/query-templates.json`。

---

## 第一步：一键初始化与自动预抽取（1 条命令）

先并行读取 `/input/task.md`、`/input/case.json`，并运行：

```bash
python3 "$SKILL_ROOT/scripts/kg_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

非默认文件名可重复加 `--material /input/paper-a.json`。此命令自动完成：
1. **多格式隔离索引**（`/app/work/material-index.json`）：支持 N 篇论文、JSON/JSONL、摘要/表格/图注、补充 XML 防重、独立 XML/MD/PDF；跳过参考文献表防 DOI 串用；检测已有图谱并记录 `missing_materials` / `parse_failures` / `duplicate_conflicts`。
2. **开箱即用脚手架与预抽取**（`/app/work/kg-spec.starter.json` + `/app/work/pre-extracted-seeds.json` + `/app/work/case-brief.md` + `/app/work/sources/source-<SID>.md`）：脚手架已预填每篇的 `Paper`、`Researcher` 节点与 `authored_by` 边；种子表自动抽好缩略语全称、**同名缩写碰撞预警 `homonym_alerts`**、量化指标+单位+表格行及 `[NUM]/[CMP]/[CITE]/[HEDGE]` 信号。
3. **契约解析与诚实检查点**：生成 `/app/work/contract-summary.json` 与早期 `partial` 检查点 `/app/output/result.json`。

---

## 第二步：深度科研精读与建模（`/app/work/kg-spec.json` + `/app/work/answer.md`）

通读 `/app/work/case-brief.md` 与各篇阅读单 `/app/work/sources/source-<SID>.md`，**直接基于 `/app/work/kg-spec.starter.json` 扩展**并保存为 `/app/work/kg-spec.json`（无需手抄 SHA-256 或重复双来源对齐引文）。

### 质量红线（决定实际效果 40 分与质量增益 25 分的关键）

1. **抽得准且全（覆盖 6 类核心科研对象，不做玩具图）**：
   - 完整覆盖原文真实出现的 `Researcher`、`Paper`、`Material`/`Sample`/`Dataset`、`Method`、`Task`、`Metric`、`Result`、`Condition`、`Concept`；**一般完整科研论文每篇应抽取 10–25+ 个实质节点与 12–30+ 条有向边**（切忌只建 2–3 个节点的极简演示图！）。
   - 将精确数值结论同时建为独立 `Result` 节点（`scope="study_instance"`，用 `has_result`/`has_value`/`has_condition` 连向 `Metric` 和 `Condition`），并在主要实体保留 `attrs` 数组。
   - 通用方法/材料/任务类别用 `scope="concept"`；具体制备样品、实验批次、训练实例、数据集划分和具体数值结论用 `scope="study_instance"`。绝不凭常识脑补原文未出现的概念。
2. **连得对且带条件**：
   - 充分建立 `uses`/`investigates`/`evaluates`/`measures`/`reports`/`compares_with`/`outperforms`/`supports`/`contradicts`/`has_result`/`has_value`/`has_condition`/`applied_to`/`part_of`/`authored_by`/`causes`/`increases`/`decreases` 有向边；
   - 每条边必须明确 `cond`（实验条件/数据集/基线，未说明写“所供正文未报告”），严格映射 `claim` 与强度：`author_result`→`direct`、`author_interpretation`→`direct`、`author_hypothesis`→`tentative`、`cited_report`→`secondary`。绝不把共现、综述转述或推测标成直接证据。
3. **对得齐且护边界**：
   - 在 `alignments` 中明确裁决跨篇同名/别名/缩写/化学式候选：概念同一性明确方可 `merged`；**同名异义（尤其 `homonym_alerts`）、类型不同或独立 `study_instance`** 必须 `kept_distinct` 并记录 `identity` 冲突；证据不足标 `candidate_unresolved`。
   - 跨篇数值或结论冲突保留双方来源、条件和短引（`both_retained`），不平均不投票；原文未报告项显式写入 `uncertainties`（`not_reported`）。
4. **查得到、答得深**：
   - 在 `queries` 中紧扣 `/input/task.md` 编写 **4–6 个高价值真实查询**（至少 3 个，多源时必含跨篇 `compare`，推荐覆盖有向 `relation`、关系过滤 `path`、`attribute`/`subgraph`、`conflicts_and_uncertainties` 与未报告负向边界）。
   - **撰写深度研究答复 `/app/work/answer.md`**：逐条直接回答 `/input/task.md` 提出的所有问题，给出具体数值对比、实验条件、精确 `(source_id / paragraph_id)` 证据定位、跨篇对齐与同名消歧依据、冲突解释及未报告/无法判断边界（不要写 1–2 句敷衍概述！）。

### 紧凑声明格式（接续 `kg-spec.starter.json`）

```json
{
  "case_id": "<case.json中的精确case_id>",
  "topic": "<明确科研主题>",
  "sources": {
    "<sid1>": {
      "nodes": [
        {
          "id": "p1-mat", "type": "Material", "name": "规范名", "scope": "concept",
          "aliases": ["原文别名或缩写"],
          "attrs": [{"name": "指标名", "value": 240, "unit": "mV", "cond": "1 M KOH, 25 °C", "p": "段落ID", "q": "连续逐字短引"}],
          "ev": [{"p": "段落ID", "q": "连续逐字短引"}]
        },
        {"id": "p1-met", "type": "Metric", "name": "过电位", "scope": "concept", "ev": [{"p": "段落ID", "q": "连续逐字短引"}]},
        {"id": "p1-res", "type": "Result", "name": "240 mV @ 10 mA cm-2", "scope": "study_instance", "ev": [{"p": "段落ID", "q": "连续逐字短引"}]}
      ],
      "edges": [
        {"id": "p1-e1", "s": "p1-mat", "p": "has_result", "o": "p1-res", "cond": "1 M KOH, 25 °C", "claim": "author_result", "ev": [{"p": "段落ID", "q": "连续逐字短引"}]},
        {"id": "p1-e2", "s": "p1-met", "p": "has_value", "o": "p1-res", "cond": "1 M KOH, 25 °C", "claim": "author_result", "ev": [{"p": "段落ID", "q": "连续逐字短引"}]}
      ]
    }
  },
  "alignments": [
    {"primary": "p1-mat", "secondary": "p2-mat", "decision": "merged", "rationale": "双篇证据理由（省略ev时引擎自动绑定双方短引）"}
  ],
  "conflicts": [
    {"id": "x-1", "kind": "numeric", "resolution": "both_retained", "nodes": ["p1-mat"], "description": "条件与数值冲突说明（省略ev时自动绑定）"}
  ],
  "uncertainties": [
    {"id": "u-1", "kind": "not_reported", "sources": ["<sid1>"], "description": "未报告字段及检索范围"}
  ],
  "queries": [
    {"query_id": "q1", "question": "任务问题1", "type": "relation", "predicate": "outperforms", "claim_type": "author_result"},
    {"query_id": "q2", "question": "跨篇对比问题", "type": "compare", "node": "p1-mat"},
    {"query_id": "q3", "question": "冲突与边界审计", "type": "conflicts_and_uncertainties"}
  ],
  "extra_contract_fields": {}
}
```

---

## 第三步：一键构建、审计、查询、导出与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/kg_engine.py" build \
  --spec /app/work/kg-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

- **增量更新模式**：若 `case-brief.md` 检测到 `/input/` 已有基础图谱，追加 `--base-graph /input/<existing-graph>.json`（ID 零重编）。
- **引文与对比保底**：引擎支持 JATS 上下标空格（如 `CO 2`、`10 mA cm −2`）的逐字片段精准回贴与同源段落自动定位，并在多源图谱缺少有效跨篇 `compare` 时自动补全兜底。

### 闭环检查与最终答复要求

查看 `/app/work/build-report.json`：
- 若为 `needs_alignment_review` 或 `needs_fix`/`validation_failed`，按提示补齐裁决或修正引文后重跑 `build`。
- 审读 `audit_summary`（`opposing_relation_alerts`、`attribute_discrepancies`、`ungrounded_nodes`、`attribution_alerts`），修正真实漏记后重跑 `build`。
- **确认 `valid=true` 后，在最终给用户的回复中直接输出完整、结构化、带 `(source_id / paragraph_id)` 原文依据的科研问答结论、图谱统计、对齐与冲突处置、未报告/无法判断边界以及产出文件路径**——不要只回复几行运行状态！

---

## 异常处理原则

- **材料缺失或 PDF 无法解析**：自动记录 `missing_material`/`parse_failure` 并将 `result.json` 设为 `partial`（全不可读则 `failed`/`unable_to_judge`），写明人工接管位置。
- **段落文本冲突**：保留双变体并记录 `source_conflict`；**查询无命中**：保留 `not_reported_in_supplied_corpus` 及 `search_scope`；**PNG 不可用**：交付 JSON/GraphML/Markdown/SVG 并注明预览受限；**连续两次同策略失败**：保留既有检查点并交付明确部分结果。
