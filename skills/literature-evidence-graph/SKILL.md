---
name: literature-evidence-graph
description: 从两篇或多篇（及增量新增）科研论文材料（支持含 JATS 段落 ID 的 JSON、表格/图表字段、JATS XML、Markdown/文本与 PDF）构建可回查的证据知识图谱；执行科研实体与关系抽取、作者自述与转述/推测区分、跨篇别名对齐与同名冲突处理、来源与段落/图表/页码绑定、增量合并与冲突审计、图谱导出（GraphML/Markdown/SVG/PNG）及至少三个真实证据查询；也用于核验已有图谱的原文引文、对齐决策与查询重放一致性。不适用于仅需单篇摘要、普通翻译、文献计量共现绘图或无需可回查图谱的一般问答。
---

# 文献证据知识图谱（Literature Evidence Graph v2.0）

## 核心原则（四条铁律）

1. **抽得准**：每个节点必须对应所供正文、摘要、表格或图注中真实出现的科研对象（`Researcher`、`Material`、`Method`、`Task`、`Metric`、`Result`、`Sample`、`Dataset`、`Condition`、`Paper`、`Concept`），保留原文表述（`aliases` / `surface_forms`），不得凭常识补全未出现的实体。通用概念用 `scope="concept"`，具体样品、模型实例、数据集划分和实验结果用 `scope="study_instance"`。
2. **连得对**：只建立有原文依据的有向关系；每条边必须明确 `predicate`、方向、`conditions`（正文未说明时写“所供正文未报告”）、`claim_type` 与 `evidence_strength`：
   - `author_result`（当前论文实测/实验结果）→ `direct`
   - `author_interpretation`（当前论文作者分析解释）→ `direct`
   - `author_hypothesis`（作者推测/设想/未来工作）→ `tentative`
   - `cited_report`（转述前人或他篇文献结论）→ `secondary`
   不得把词项共现、综述转述或未验证推测写成直接证据。
3. **对得齐**：严禁仅凭名称或缩写自动合并。审读跨篇候选的双来源原文与语料缩略语表：概念同一性明确方可 `merged`；同名异义（如不同论文中相同缩写展开不同）、类型不同或独立研究实例必须 `kept_distinct` 并记录 `identity` 冲突；证据不足必须 `candidate_unresolved`（自动生成 `unresolved_identity`）。
4. **查得到、回得去**：每个实质节点、属性与边必须绑定独立论文的 `source_id`、真实位置标识（JATS `paragraph_id`、表格/图表 ID 或 PDF 页码段落）与连续逐字原文短引；所有查询必须由 `query_graph.py` 实际执行并返回结果子图、支持短引及关联冲突/不确定性。

---

## 环境与资源

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

不得将当前工作目录当作 `$SKILL_ROOT`。核心流程仅依赖 Python 3.9+ 标准库，完全离线运行；PNG 预览优先使用环境预装的 PyMuPDF（渲染同一份 SVG），备选 Matplotlib；PDF 解析在存在 PDF 材料时自动调用 PyMuPDF/pypdf 并优雅处理损坏或扫描件。

- `assets/graph-schema.json`：图谱交换 Schema（v1.0 兼容扩展）。
- `assets/query-templates.json`：10 类可复用科研图谱查询模板。
- `references/method.md`：实体、关系、证据强度、对齐与冲突判定规范。
- `references/usage.md`：完整 CLI 参数、查询类型说明与合成调用示例。
- `references/annotation-guide.md`：科研知识图谱标注经验与常见陷阱对照表。
- `examples/synthetic-electrocatalysis-demo/`：完整 3 篇增量更新合成示例（明确标明非正式案例）。

---

## 五阶段执行工作流

### 阶段 1：一键引导、材料索引与语料信号分析

首先读取 `/input/task.md` 与 `/input/case.json`，确认任务主题、必答问题及 `output_contract`，然后运行：

```bash
python3 "$SKILL_ROOT/scripts/bootstrap_case.py" \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

- 若论文采用非默认文件名，可重复传入 `--material /input/paper-a.json --material /input/paper-b.json`。
- 该命令一步完成：
  1. 索引全部材料（自动识别 `primary/secondary/material.json`、manifest 引用文件、N 篇论文、表格/图注/摘要、JATS XML/MD/PDF；严格执行 DOI 与 `source_id` 边界隔离；记录 `missing_materials`、`parse_failures`、`duplicate_conflicts`）→ `/app/work/material-index.json`；
  2. 生成带信号标注的可读语料摘要 → `/app/work/corpus-digest.md` 与 `/app/work/extraction-hints.json`（自动挖掘缩略语全称表、跨篇同名缩写碰撞预警 `homonym_alerts`、`[NUM]` 量化指标段、`[CMP]` 比较/因果/矛盾段、`[CITE]` 引用转述段、`[HEDGE]` 推测/未报告段）；
  3. 解析原输出契约 → `/app/work/contract-summary.json`；
  4. 写入诚实的早期 `partial` 检查点 → `/app/output/result.json`（不覆盖已有文件）。

**阅读检查**：打开 `/app/work/bootstrap-summary.json`、`/app/work/contract-summary.json` 和 `/app/work/corpus-digest.md`。核对各篇独立 `source_id`、DOI、段落数以及 **Critical Alerts**（缺失材料、解析失败、文本冲突或同名缩写碰撞）。绝不将根级或第一篇论文的 DOI、题名、作者套用给其他论文。

---

### 阶段 2：分篇深度抽取、元数据水合与单篇校验

针对索引出的**每一篇**独立来源 `SID`（2 篇、3 篇或 N 篇均适用），通读 `corpus-digest.md` 中该来源的全文（特别关注 `[NUM]`、`[CMP]`、`[CITE]`、`[HEDGE]` 及表格/图注），写出简洁的单篇草稿 `/app/work/draft-<SID>.json`：

- 节点和边使用来源专属稳定前缀（如首篇 `p-n001`/`p-e001`，次篇 `s-n001`/`s-e001`，第三篇 `t-n001`/`t-e001`）。
- 尽量完整覆盖任务及原文真实涉及的科研对象：核心方法、材料/体系、研究任务、关键评价指标、带数值与条件的具体实验结果、具体样品/数据集、实验条件、关键研究者/论文。
- 无需手抄 64 位 SHA-256 或完整作者列表；草稿只需提供 `case_id`、`topic`、`nodes`、`edges`（及单篇内 `conflicts`/`uncertainties`），随后用 `prepare_fragment.py` 自动从 `material-index.json` 水合真实来源元数据与哈希，并精准对齐 Unicode 标点（绝不篡改原文）：

```bash
python3 "$SKILL_ROOT/scripts/prepare_fragment.py" \
  --draft /app/work/draft-<SID>.json --index /app/work/material-index.json \
  --source-id "<SID>" --case-id "$CASE_ID" --sync-index-issues \
  --output /app/work/graph-<SID>.json

python3 "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/work/graph-<SID>.json --index /app/work/material-index.json \
  --case-id "$CASE_ID" --allow-incomplete-corpus \
  --output /app/work/val-<SID>.json
```

若 `prepare_fragment.py` 报告 `unresolved_quotes` 或 `validate_graph.py` 报错（会给出精确建议段落），立即按原文修正，直到每篇单篇校验 `valid=true`；同时审读 `entity_not_grounded_in_quote`、`possible_cited_report_as_direct`、`possible_speculation_as_direct` 警告，确认无常识脑补或转述误标。

---

### 阶段 3：跨篇候选对齐、增量合并与冲突审计

若语料仅 1 篇有效来源（或其余材料缺失/解析失败），将单篇图谱补充 `missing_material`/`parse_failure` 不确定性后直接作为 `/app/output/knowledge-graph.json` 进入阶段 4。

若语料有 2 篇或 N 篇来源，按增量顺序逐篇合并（首篇为基线 `current.json`，依次合入第 2 篇、第 3 篇……始终保留既有节点与边 ID 不重编号）：

```bash
# 3.1 生成多信号候选、双篇对照审读表与预填引文的决策模板（不自动合并）
python3 "$SKILL_ROOT/scripts/suggest_alignments.py" \
  --primary /app/work/graph-<SID1>.json --secondary /app/work/graph-<SID2>.json \
  --hints /app/work/extraction-hints.json \
  --output /app/work/alignment-candidates.json \
  --review-md /app/work/alignment-review.md \
  --template-out /app/work/alignment-decisions.template.json
```

1. 打开 `/app/work/alignment-review.md` 与 `/app/work/alignment-decisions.template.json`，逐条核对双方原文与上下文，补充脚本未发现的跨语种/深层语义同义候选。
2. 将模板另存为 `/app/work/alignment-decisions.json`：把每条 `REVIEW_REQUIRED` 改为 `merged`、`kept_distinct` 或 `candidate_unresolved`，写清具体证据理由（模板已预填双来源逐字短引，可补充更佳引文）；并在 `conflicts` 中记录已识别的 `identity`、`numeric`、`qualitative` 或 `condition` 冲突。
   - **研究实例保护**：`study_instance` 默认禁止跨篇合并，除非有明确唯一标识/同一样品陈述并显式设置 `allow_instance_merge: true`。
   - **一对多候选**：同一新篇节点可与多个基线节点成对决策，但最多只能有一个 `merged` 目标。
3. 执行增量合并并自动运行跨篇冲突与质量审计：

```bash
python3 "$SKILL_ROOT/scripts/merge_graphs.py" \
  --primary /app/work/graph-<SID1>.json --secondary /app/work/graph-<SID2>.json \
  --decisions /app/work/alignment-decisions.json \
  --output /app/output/knowledge-graph.json \
  --audit-output /app/work/graph-audit.json \
  --audit-md /app/work/graph-audit.md
```

（若有第 3 篇论文，以上一步输出的中间图谱为 `--primary`、第 3 篇为 `--secondary` 重复上述 3.1–3.3，最后输出至 `/app/output/knowledge-graph.json`。）

**审读审计报告**：打开 `/app/work/graph-audit.md`，检查自动发现的跨篇相反谓词（`increases` vs `decreases`、反向 `outperforms` 等）、同节点跨篇属性数值差异、平行边条件差异与孤立节点；若确认存在真实科学冲突或未报告边界，补充到 `conflicts` / `uncertainties` 后再进入查询阶段。

---

### 阶段 4：执行真实图谱查询（至少 3 个）

参考 `assets/query-templates.json` 与 `/input/task.md` 的具体问题，编写 `/app/output/query-plan.json`：

- 必须优先覆盖 `task.md` 中提出的全部问题，总计不少于 **3 个**实际查询。
- 多来源图谱必须包含至少 1 个跨篇 `compare` 查询（作用于已对齐概念节点，或 `nodes: ["p-...", "s-..."]` 并列对照两个保持不同的实例）。
- 推荐覆盖：实体/邻域或有向关系查询、跨篇 `compare` 查询、关系过滤 `path` 或 `subgraph` 查询、冲突与不确定性审计（`conflicts_and_uncertainties`）或未报告关系的负向边界验证查询。
- 支持的查询类型：`find_entity`、`neighbors`、`relation`、`attribute`、`compare`、`path`（支持 `predicate`/`predicates`、`directed`、`source_id`、`claim_type`）、`subgraph`、`conflicts_and_uncertainties`。

```bash
python3 "$SKILL_ROOT/scripts/query_graph.py" \
  --graph /app/output/knowledge-graph.json \
  --queries /app/output/query-plan.json \
  --output /app/output/query-results.json \
  --markdown /app/output/query-results.md
```

严禁手工篡改 `query-results.json`；任何图谱修改后必须重新执行 `query_graph.py` 更新 `graph_sha256`。若查询返回 `ambiguous`，改用精确 `node_id`；若返回 `not_reported_in_supplied_corpus`，如实保留结果与检索范围。

---

### 阶段 5：导出、联合校验、自动组装契约结果与终验

```bash
# 5.1 导出 GraphML、Markdown 仪表盘、带图例 SVG 与 PNG 预览
python3 "$SKILL_ROOT/scripts/export_graph.py" \
  --graph /app/output/knowledge-graph.json \
  --output-dir /app/output --basename knowledge-graph

# 5.2 图谱、引文、候选覆盖与查询重放联合校验
python3 "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/output/knowledge-graph.json \
  --index /app/work/material-index.json \
  --candidates /app/work/alignment-candidates.json \
  --query-plan /app/output/query-plan.json \
  --query-results /app/output/query-results.json \
  --case-id "$CASE_ID" \
  --output /app/output/validation.json
```

接着撰写精炼的 `/app/work/answer-draft.json`（仅包含直接回答 `task.md` 全部问题的 `answer` 综述文本、关键证据定位、冲突与未报告边界说明，以及 `output_contract` 要求的任何自定义字段；不要手工粘贴巨大的 graph/queries），再用 `assemble_result.py` 自动组装并终验 `/app/output/result.json`：

```bash
# 5.3 自动按 output_contract 组装 result.json 并复制索引至输出目录
python3 "$SKILL_ROOT/scripts/assemble_result.py" \
  --case /input/case.json \
  --graph /app/output/knowledge-graph.json \
  --query-results /app/output/query-results.json \
  --graph-validation /app/output/validation.json \
  --output-dir /app/output \
  --draft /app/work/answer-draft.json \
  --index /app/work/material-index.json --copy-index \
  --output /app/output/result.json

# 5.4 最终契约与指纹校验
python3 "$SKILL_ROOT/scripts/validate_result.py" \
  --case /input/case.json \
  --result /app/output/result.json \
  --graph /app/output/knowledge-graph.json \
  --query-results /app/output/query-results.json \
  --graph-validation /app/output/validation.json \
  --output-dir /app/output \
  --output /app/output/result-validation.json
```

交付前必须确认 `validation.json` 与 `result-validation.json` 均为 **`valid=true`**。

---

## 异常识别与安全处置

- **材料缺失或 PDF 无法解析（损坏/纯扫描图）**：`material_index.py` 会记录 `missing_materials` / `parse_failures` 而非崩溃；对可读来源完成单篇/部分图谱，添加 `missing_material` 或 `parse_failure` 不确定性，`status` 必须设为 `partial`（全部不可读则 `failed`/`unable_to_judge`），写明人工接管位置，绝不伪装全部成功。
- **同 `paragraph_id` 存在冲突文本变体**：保留双方变体，通过 `--sync-index-issues` 或手动记录 `source_conflict`，不得静默忽略。
- **实体同名但身份不同**：保持各自节点，决定为 `kept_distinct` 并添加 `identity` 冲突。
- **跨篇数值或结论冲突**：保留各自来源、条件和短引，不求平均、不投票、不静默择一；记录 `numeric`/`qualitative`/`condition` 冲突。
- **查询无结果**：如实保留 `not_reported_in_supplied_corpus` 与 `search_scope`，不凭外部常识填空。
- **PNG 渲染后端不可用**：仍交付 JSON、GraphML、Markdown、SVG 与查询报告，明确说明仅 PNG 预览受限。
- **脚本报错**：保留已写入的 `result.json` 检查点，定位原因并修复；同一策略连续两次失败即停止并交付明确的部分结果与失败原因。

---

## 最终自查清单

- [ ] 所有有效来源均有独立且通过元数据/哈希核验的 `sources`、节点与边；无根元数据串用。
- [ ] 所有节点/属性/边的短引通过逐字原文匹配，无未核验的 `entity_not_grounded_in_quote` 或 `possible_cited_report_as_direct`。
- [ ] 所有跨篇候选均完成双来源证据审读，同名异义与不同实例保持 `kept_distinct`。
- [ ] 至少 3 个查询由 `query_graph.py` 实跑并通过确定性重放与 `graph_sha256` 绑定；多来源时含有效跨篇 `compare`。
- [ ] `validation.json` 与 `result-validation.json` 均为 `valid=true`，所有声明产物真实非空。
