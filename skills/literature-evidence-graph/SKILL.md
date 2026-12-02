---
name: literature-evidence-graph
description: 从两篇或多篇（含增量新增或已有图谱更新）科研论文材料（支持含 JATS 段落 ID 的 JSON、摘要/表格/图注、JATS XML、Markdown/文本与 PDF）构建可回查的证据知识图谱；执行深度科研实体与有向关系抽取、作者自述/转述/推测区分、跨篇别名对齐与同名冲突处置、来源与位置绑定、N 篇增量合并、跨篇冲突审计、图谱导出（GraphML/Markdown/SVG/PNG）及至少三个真实证据查询；也用于核验已有图谱的原文引文、对齐决策与查询重放一致性。不适用于仅需单篇摘要、普通翻译、文献计量共现绘图或无需可回查图谱的一般问答。
---

# 文献证据知识图谱（Literature Evidence Graph v3.0）

用 **2 条核心命令（`init` → 深度科研建模写 1 份紧凑 `kg-spec.json` → `build`）** 在极少轮次内交付**高覆盖、强核验、零幻觉**的多篇科研证据知识图谱与完整契约结果。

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

非默认文件名可重复加 `--material /input/paper-a.json`。此命令 1 秒内完成：
1. **严格来源隔离索引**（`/app/work/material-index.json`）：支持 N 篇论文、摘要/表格/图注、补充 XML 防重与独立 XML/MD/PDF；跳过参考文献表防 DOI 串用；检测已有图谱并记录 `missing_materials` / `parse_failures` / `duplicate_conflicts`。
2. **确定性自动预抽取**（`/app/work/pre-extracted-seeds.json` + `/app/work/case-brief.md` + 分篇阅读单 `/app/work/sources/source-<SID>.md`）：自动抽好各篇作者/论文锚点、缩略语全称表、**跨篇同名缩写碰撞预警 `homonym_alerts`**、量化指标+单位+表格行、以及 `[NUM]/[CMP]/[CITE]/[HEDGE]` 信号标记。
3. **契约解析与诚实检查点**：生成 `/app/work/contract-summary.json` 与不覆盖旧结果的早期 `partial` 检查点 `/app/output/result.json`。

---

## 第二步：科研精读与编写 1 份紧凑声明（`/app/work/kg-spec.json`）

阅读 `/app/work/case-brief.md` 与各篇分篇阅读单 `/app/work/sources/source-<SID>.md`，围绕 `/input/task.md` 的**全部问题和对象范围**做深度科学建模，写入唯一核心文件 `/app/work/kg-spec.json`。

### 质量红线（四条铁律，直接决定得分上限）

1. **抽得准且全**：结合预抽取的缩略语、数值与表格种子，系统覆盖原文真实出现的核心对象（`Researcher`/`Paper`/`Material`/`Method`/`Task`/`Metric`/`Result`/`Sample`/`Dataset`/`Condition`/`Concept`），保留原文 `aliases`/`surface_forms`，绝不凭常识脑补未出现的实体；通用概念用 `scope="concept"`，具体制备样品、训练实例、数据集划分和具体实验结果用 `scope="study_instance"`。
2. **连得对且带条件**：充分抽取 `uses`/`investigates`/`evaluates`/`measures`/`reports`/`compares_with`/`outperforms`/`supports`/`contradicts`/`has_result`/`has_value`/`has_condition`/`applied_to`/`part_of`/`authored_by`/`causes`/`increases`/`decreases` 等有向关系；每条边明确实验条件 `cond`（正文未说明写“所供正文未报告”），严格区分归因 `claim`：
   - `author_result`（实测结果）→ `direct`
   - `author_interpretation`（作者解释）→ `direct`
   - `author_hypothesis`（作者推测/设想）→ `tentative`
   - `cited_report`（转述他篇文献）→ `secondary`
   绝不把共现、综述转述或推测标成直接证据。
3. **对得齐且护边界**：在 `alignments` 中对所有跨篇同名/别名/缩写/化学式候选明确裁决：概念同一性明确方可 `merged`；**同名异义（尤其 `homonym_alerts`）、类型不同或独立 `study_instance`** 必须 `kept_distinct` 并记录 `identity` 冲突；证据不足必须 `candidate_unresolved`。跨篇数值/结论冲突保留双方来源与条件（`both_retained`），不平均不投票；正文未报告项显式写入 `uncertainties`（`not_reported`）。
4. **查得到、答得深**：在 `queries` 中紧扣 `/input/task.md` 编写 **4–6 个高价值真实查询**（至少 3 个，多源时必含跨篇 `compare`，推荐覆盖有向 `relation`、关系过滤 `path`、`attribute`/`subgraph`、`conflicts_and_uncertainties` 及未报告负向边界）；在 `answer` 中**逐条直答 `task.md` 全部问题**，标清精确 `(source_id / paragraph_id)`、量化数值与条件、对齐/冲突结论及未报告边界。

### 紧凑声明格式（无需手抄 SHA-256、作者元数据或重复双来源对齐引文）

```json
{
  "case_id": "<case.json中的精确case_id>",
  "topic": "<明确科研主题>",
  "sources": {
    "<sid1>": {
      "nodes": [
        {
          "id": "p-n1", "type": "Material", "name": "规范名", "scope": "concept",
          "aliases": ["缩写或原文别名"],
          "attrs": [{"name": "指标名", "value": 240, "unit": "mV", "cond": "条件", "p": "段落ID", "q": "连续逐字短引"}],
          "ev": [{"p": "段落ID", "q": "连续逐字短引"}]
        }
      ],
      "edges": [
        {
          "id": "p-e1", "s": "p-n1", "p": "outperforms", "o": "p-n2",
          "cond": "具体实验条件或所供正文未报告", "claim": "author_result",
          "ev": [{"p": "段落ID", "q": "同时支撑主体、方向与客体的连续逐字短引"}]
        }
      ]
    },
    "<sid2>": { "nodes": [], "edges": [] }
  },
  "alignments": [
    {"primary": "p-n1", "secondary": "s-n1", "decision": "merged", "rationale": "双篇依据说明（省略ev时引擎自动绑定双方逐字短引）"}
  ],
  "conflicts": [
    {"id": "x-1", "kind": "identity", "resolution": "kept_distinct", "nodes": ["p-sc", "s-sc"], "description": "冲突描述（省略ev时自动绑定关联节点/边短引）"}
  ],
  "uncertainties": [
    {"id": "u-1", "kind": "not_reported", "sources": ["<sid1>", "<sid2>"], "description": "未报告字段及检索范围"}
  ],
  "queries": [
    {"query_id": "q1", "question": "任务问题1", "type": "relation", "predicate": "outperforms", "claim_type": "author_result"},
    {"query_id": "q2", "question": "跨篇对比问题", "type": "compare", "node": "p-n1"},
    {"query_id": "q3", "question": "路径或冲突问题", "type": "conflicts_and_uncertainties"}
  ],
  "answer": "逐条直答 task.md 全部问题的结构化综述，附精确 (source_id/paragraph_id) 定位、条件、对齐与冲突边界。",
  "extra_contract_fields": {}
}
```

---

## 第三步：一键构建、合并、审计、查询、导出与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/kg_engine.py" build \
  --spec /app/work/kg-spec.json --case /input/case.json \
  --index /app/work/material-index.json --work /app/work --output /app/output
```

- **增量更新模式**：若 `case-brief.md` 检测到 `/input/` 已有基础图谱，追加 `--base-graph /input/<existing-graph>.json`，引擎将自动保留全部既有节点/边 ID 零重编。
- 此命令一次性执行：元数据/哈希水合 → Unicode/标点短引回贴与同源精确段落自动定位 → 8 信号跨篇候选覆盖核验 → N 篇增量合并 → 跨篇相反谓词/数值差异/未落地实体/转述误标审计 → 确定性查询与重放哈希 → GraphML/Markdown/SVG/PNG 导出 → `validation.json` → 按原 `output_contract` 自适应组装 `result.json` → `result-validation.json`。

### 闭环修复与交付确认

查看命令输出的 JSON 报告（同时保存在 `/app/work/build-report.json`）：
- 若返回 `needs_alignment_review`：按列出的遗漏候选对与双篇引文，在 `kg-spec.json["alignments"]` 补齐裁决并重跑 `build`。
- 若返回 `needs_fix` 或 `validation_failed`：按报错的 `unresolved_quotes`（附原文段落预览）或 `graph_errors` 修正 `kg-spec.json` 并重跑 `build`。
- 同时检查 `audit_summary`（`opposing_relation_alerts`、`attribute_discrepancies`、`ungrounded_nodes`、`attribution_alerts`）：如有真实冲突或误标，补充修正后重跑 `build`。
- 确认 `valid=true`（即 `validation.json` 与 `result-validation.json` 均通过）即可交付最终答复，简明汇报状态、实体/边/对齐/冲突/查询数量、关键发现及输出路径。

---

## 异常处理原则

- **缺失材料或 PDF 无法解析（损坏/纯扫描图）**：引擎自动在图谱补录 `missing_material`/`parse_failure` 并将 `result.json` 的 `status` 诚实设为 `partial`（全不可读则 `failed`/`unable_to_judge`），保留其余有效来源成果并说明人工接管点。
- **同 `paragraph_id` 文本变体冲突**：引擎自动保留双变体并记录 `source_conflict`。
- **查询无命中**：保留 `not_reported_in_supplied_corpus` 及 `search_scope`，不用外部常识填空。
- **PNG 后端不可用**：仍交付 JSON/GraphML/Markdown/SVG 与查询报告，注明仅 PNG 预览受限。
- **连续两次同策略失败**：保留既有检查点与错误报告并明确交付部分结果。
