---
name: literature-evidence-graph
description: 从两篇或多篇（含增量新增或已有图谱更新）科研论文材料（支持含 JATS 段落 ID 的 JSON、无 manifest 仅含 DOI 的 JSON、JSONL、摘要/表格/图注、JATS XML、Markdown/文本与 PDF）构建可回查的证据知识图谱；执行高覆盖科研实体（研究者/论文/材料/方法/任务/指标/结果/样品/数据集/条件）与有向关系抽取、作者自述/转述/推测区分、跨篇别名对齐与同名冲突处置、来源与位置绑定、N 篇增量合并、跨篇冲突审计、多格式图谱导出（交互式 HTML/Markdown 报告/CSV/GraphML/SVG/PNG）及至少三个真实证据查询；也用于核验已有图谱的原文引文、对齐决策与查询重放一致性。不适用于仅需单篇摘要、普通翻译、文献计量共现绘图或无需可回查图谱的一般问答。
---

# 文献证据知识图谱（Literature Evidence Graph v5.0）

用 **1 轮收敛的 2 条核心命令（`init` → 深度科研建模写 `kg-spec.json` 与 `answer.md` → `build`）** 构建**高覆盖、强核验、零卡死、自带交互式探索器与跨篇对照表**的科研证据知识图谱。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心流程仅需 Python 3.9+ 标准库（完全离线）；可选 PyMuPDF/Matplotlib 渲染 PNG、PyMuPDF/pypdf 解析 PDF。规则细节见 `references/method.md`、`references/annotation-guide.md`、`references/usage.md`、`assets/graph-schema.json`、`assets/query-templates.json`。

---

## 第一步：一键初始化与自动预抽取（1 条命令）

先并行读取 `/input/task.md`、`/input/case.json`（确认全部任务问题、定制交付物要求与 `output_contract`），并运行：

```bash
python3 "$SKILL_ROOT/scripts/kg_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

非默认文件名可重复加 `--material /input/paper-a.json`。此命令自动完成：
1. **多格式隔离索引**（`/app/work/material-index.json`）：支持 N 篇论文、JATS JSON / 无 manifest 仅含 DOI 的论文 JSON / JSONL / 非 JATS 章节文本、摘要/表格/图注、补充 XML 防重、独立 XML/MD/PDF 与最深 3 层子目录；跳过参考文献表防 DOI 串用；检测已有图谱并记录 `missing_materials` / `parse_failures` / `duplicate_conflicts`。
2. **脚手架与跨篇候选预抽取**（`/app/work/kg-spec.starter.json` + `/app/work/pre-extracted-seeds.json` + `/app/work/case-brief.md` + `/app/work/sources/source-<SID>.md`）：脚手架预填每篇 `Paper`、`Researcher`（`scope="concept"`）与 `authored_by` 边，并在 `_starter_notes.pre_detected_cross_paper_candidates` 预列**共著作者、跨篇同义缩写与同名碰撞预警 `homonym_alerts`**；种子表自动抽取缩略语全称、量化指标+单位+表格行及 `[NUM]/[CMP]/[CITE]/[HEDGE]` 信号。
3. **契约解析与诚实检查点**：准确过滤契约说明性元数据（如 `format`/`notes`/`output_file`）后写入 `/app/work/contract-summary.json` 与早期 `partial` 检查点 `/app/output/result.json`。

---

## 第二步：深度科研精读与建模（`/app/work/kg-spec.json` + `/app/work/answer.md`）

通读 `/app/work/case-brief.md` 与各篇阅读单 `/app/work/sources/source-<SID>.md`，**直接基于 `/app/work/kg-spec.starter.json` 扩展**并保存为 `/app/work/kg-spec.json`。

### 质量红线（直接决定实际效果 40 分与质量增益 25 分）

1. **抽得准且全（覆盖 6 类核心科研对象）**：
   - 完整覆盖原文真实出现的 `Researcher`、`Paper`、`Material`/`Sample`/`Dataset`、`Method`、`Task`、`Metric`、`Result`、`Condition`、`Concept`；**完整科研论文每篇通常应抽取 10–25+ 个实质节点与 12–30+ 条有向边**（引擎支持常见科学同义类型如 `Model`/`Algorithm`/`Catalyst`/`Conclusion` 自动归一，绝不凭常识脑补原文未出现的实体）。
   - 将精确数值结论建为独立 `Result` 节点（`scope="study_instance"`，用 `has_result`/`has_value`/`has_condition` 连向主体、`Metric` 和 `Condition`），并在主要实体保留 `attrs` 数组。
2. **连得对且带条件**：
   - 使用标准有向谓词（常见自然动词如 `improves`/`achieves`/`cites` 亦自动映射，未知动词安全映射为 `other` + `predicate_label`）；
   - 每条边必须明确 `cond`（未说明写“所供正文未报告”），严格映射 `claim` 与强度：`author_result`→`direct`、`author_interpretation`→`direct`、`author_hypothesis`→`tentative`、`cited_report`→`secondary`。绝不把共现、综述转述或推测标成直接证据。
3. **对得齐且护边界（1 轮安全收敛）**：
   - 在 `alignments` 中明确裁决共著作者（`merged`）、同义概念（`merged`）与同名异义碰撞（`homonym_alerts` 必标 `kept_distinct` + `identity` 冲突）；不同物理样品/研究实例必须 `kept_distinct`。
   - 跨篇数值或结论冲突保留双方来源、条件和短引（`both_retained`）；原文未报告项显式写入 `uncertainties`（`not_reported`）。
4. **查得到、答得深**：
   - 在 `queries` 中紧扣 `/input/task.md` 编写 **4–6 个高价值真实查询**（至少 3 个，多源时必含跨篇 `compare`，推荐覆盖有向 `relation`、关系过滤 `path`、`attribute`/`subgraph`、`conflicts_and_uncertainties` 与未报告边界）；查询参数误填实体名时引擎会自动解析对应唯一 `node_id`。
   - **撰写详实科研答复 `/app/work/answer.md`**：逐条直接回答 `/input/task.md` 全部问题，给出具体数值对比、实验条件、精确 `(source_id / paragraph_id)` 证据定位、跨篇对齐与同名消歧依据、冲突解释及未报告/无法判断边界。

---

## 第三步：一键构建、多维导出、审计与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/kg_engine.py" build \
  --spec /app/work/kg-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

- **增量更新**：若 `/input/` 已有基础图谱，追加 `--base-graph /input/<existing-graph>.json`（ID 零重编）。
- **严格对齐拦截（可选）**：追加 `--strict-alignments` 可在漏审候选时返回 `rc=1`；默认 1 轮收敛模式下，未显式列出的候选会被保守标为 `candidate_unresolved` 并记入 `unresolved_identity` 不确定性，不阻塞交付且不自动错并。
- **5 级无损原句对齐**：自动兼容精确匹配、Unicode 标点/连字符、JATS 上下标空格（`CO2`↔`CO 2`、`10 mA cm −2`）、省略号锚点（`...`）与同段严格保数值句锚点，始终回填 100% 原文逐字切片。
- **v5.0 交付矩阵（`/app/output/`）**：除 `result.json`、`knowledge-graph.json`、`.graphml`、`.md`、`.svg`、`.png`、`query-results.*`、`validation.json` 与 `result-validation.json` 外，自动产出**交互式离线 HTML 探索器**（`knowledge-graph.html`）、**结构化 CSV 表**（`-nodes.csv` / `-edges.csv`）与**出版级跨篇对照报告**（`knowledge-graph-report.md`，含溯源评分卡与跨篇对照矩阵）。

### 闭环复查与终端答复规范

检查 `/app/work/build-report.json`：
- 确认 `valid=true`；若存在真实漏裁的 `deferred_alignment_candidates`，可补充到 `alignments` 后重跑 `build` 进一步提升跨篇对齐完整度。
- 审读 `quality_metrics`（落地率、归因纯度、6 类核心实体覆盖率、冲突捕获率）与 `audit_summary` 预警。
- **在最终向用户回复时，直接输出完整、结构化、带 `(source_id / paragraph_id)` 原文引用的全部任务问答结论、跨篇对比摘要、对齐与冲突处置、未报告/无法判断边界、质量评分卡与完整产出文件路径（含 `knowledge-graph.html` 与 `knowledge-graph-report.md`）**。

---

## 异常处理原则

- **材料缺失或 PDF 无法解析**：自动记录 `missing_material`/`parse_failure`，保留可读论文图谱并将 `result.json` 诚实设为 `partial`（全不可读则 `failed`/`unable_to_judge`），写明人工接管位置。
- **段落文本冲突**：保留双变体并记录 `source_conflict`；**查询无命中**：返回 `not_reported_in_supplied_corpus` 及检索范围；**单步异常或校验报错**：读取 `build-report.json` 修复对应节点/引文后重跑 `build`，任何情形均确保 `/app/output/result.json` 保留诚实检查点。
