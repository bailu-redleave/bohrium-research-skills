---
name: literature-evidence-graph
description: 从两篇或多篇（含增量新增）科研论文材料（支持含 JATS 段落 ID 的 JSON、摘要/表格/图注、JATS XML、Markdown/文本与 PDF）构建可回查的证据知识图谱；执行实体与关系抽取、作者自述/转述/推测区分、跨篇别名对齐与同名冲突处理、来源与位置绑定、N 篇增量合并与冲突审计、图谱导出（GraphML/Markdown/SVG/PNG）及至少三个真实查询；也用于核验已有图谱的原文引文、对齐决策与查询重放一致性。不适用于仅需单篇摘要、普通翻译、文献计量绘图或无需可回查图谱的一般问答。
---

# 文献证据知识图谱（Literature Evidence Graph）

## 四条核心原则

1. **抽得准**：实体必须来自原文真实出现的研究对象（`Researcher`/`Material`/`Method`/`Task`/`Metric`/`Result`/`Sample`/`Dataset`/`Condition`/`Paper`/`Concept`），保留原文表述（`aliases`/`surface_forms`），不得凭常识补全。通用概念用 `scope="concept"`，具体样品、模型实例、数据集与实验结果用 `scope="study_instance"`。
2. **连得对**：每条边明确有向 `predicate`、`conditions`（未说明写“所供正文未报告”）、`claim_type` 与 `evidence_strength`：`author_result`→`direct`、`author_interpretation`→`direct`、`author_hypothesis`→`tentative`、`cited_report`→`secondary`。绝不把共现、综述转述或未验证推测写成直接证据。
3. **对得齐**：绝不按名称或缩写自动合并。审读双来源原文与语料缩略语表：概念同一性明确方可 `merged`；同名异义、类型不同或独立研究实例必须 `kept_distinct`（同名冲突记 `identity` 冲突）；证据不足标 `candidate_unresolved`（自动生成 `unresolved_identity`）。
4. **查得到、回得去**：每个实质节点、属性与边绑定独立论文 `source_id`、真实定位（JATS `paragraph_id`/摘要/表格/图注/PDF 页码）与连续逐字短引；全部查询由 `query_graph.py` 实跑并返回子图、短引及关联冲突/不确定性。

---

## 环境与参考资源

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

仅依赖 Python 3.9+ 标准库（离线运行）；可选 PyMuPDF/Matplotlib 渲染 PNG、PyMuPDF/pypdf 解析 PDF。规则与模板见 `assets/graph-schema.json`、`assets/query-templates.json`、`references/method.md`、`references/usage.md`、`references/annotation-guide.md`，3 篇合成增量演示见 `examples/synthetic-electrocatalysis-demo/`。

---

## 五阶段执行剧本

### 阶段 1：读题引导、多格式索引与语料信号分析

先通读 `/input/task.md` 与 `/input/case.json`，记清 `CASE_ID`、必答科学问题、要求的实体/关系范围和 `output_contract`，然后执行一键引导：

```bash
python3 "$SKILL_ROOT/scripts/bootstrap_case.py" \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

非默认文件名可重复传 `--material /input/paper-a.json`。此命令自动产出：
- `/app/work/material-index.json`（严格隔离 DOI 与 `source_id`，跳过参考文献表防串用，记录 `missing_materials`/`parse_failures`/`duplicate_conflicts`）；
- `/app/work/corpus-digest.md`、`/app/work/extraction-hints.json` 与分篇阅读单 `/app/work/sources/source-<SID>.md`（标注 `[NUM]`/`[CMP]`/`[CITE]`/`[HEDGE]`/`[TABLE]`/`[FIGURE]`、缩略语表与同名缩写碰撞预警 `homonym_alerts`）；
- `/app/work/contract-summary.json` 及早期 `partial` 检查点 `/app/output/result.json`。

打开 `bootstrap-summary.json`、`contract-summary.json` 与 `corpus-digest.md`，先查 **Critical Alerts** 与各篇独立 DOI/段落数。绝不将第一篇元数据套给其他论文。

### 阶段 2：分篇深度抽取、水合与校验

逐篇阅读 `/app/work/sources/source-<SID>.md`（全文精读，重点覆盖任务关切对象及 `[NUM]`/`[CMP]`/`[CITE]`/`[HEDGE]`/`[TABLE]`/`[FIGURE]`），为每篇独立来源编写精简草稿 `/app/work/draft-<SID>.json`（稳定前缀如 `p-n001`/`s-n001`/`t-n001`；无需手抄 SHA-256 或完整作者表），再水合并单篇校验：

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

修复所有错误（引文失配会提示精确段落），审读 `entity_not_grounded_in_quote`、`possible_cited_report_as_direct`、`possible_speculation_as_direct` 警告，确保每篇均 `valid=true`。

### 阶段 3：跨篇候选审读、增量合并与冲突审计

若仅 1 篇有效来源，补充缺失/解析失败不确定性后直接复制为 `/app/output/knowledge-graph.json` 进阶段 4。若 ≥2 篇，逐篇增量合并（3 篇及以上时链式以前一步输出为 `--primary`，始终保留既有 ID 零重编）：

```bash
python3 "$SKILL_ROOT/scripts/suggest_alignments.py" \
  --primary /app/work/graph-<SID1>.json --secondary /app/work/graph-<SID2>.json \
  --hints /app/work/extraction-hints.json \
  --output /app/work/alignment-candidates.json \
  --review-md /app/work/alignment-review.md \
  --template-out /app/work/alignment-decisions.template.json
```

打开 `alignment-review.md` 与 `alignment-decisions.template.json`，补充脚本未覆盖的跨语种/语义候选，将所有 `REVIEW_REQUIRED` 替换为 `merged`/`kept_distinct`/`candidate_unresolved` 并写清双来源依据，在 `conflicts` 中记录同名/数值/定性/条件冲突，保存为 `/app/work/alignment-decisions.json` 后执行合并与审计：

```bash
python3 "$SKILL_ROOT/scripts/merge_graphs.py" \
  --primary /app/work/graph-<SID1>.json --secondary /app/work/graph-<SID2>.json \
  --decisions /app/work/alignment-decisions.json \
  --output /app/output/knowledge-graph.json \
  --audit-output /app/work/graph-audit.json --audit-md /app/work/graph-audit.md
```

审读 `graph-audit.md` 自动发现的跨篇相反谓词、同节点数值差异、条件差异与孤立节点，补充必要冲突/不确定性后再定稿图谱。

### 阶段 4：执行至少 3 个真实查询

围绕 `/input/task.md` 的全部问题编写 `/app/output/query-plan.json`（≥3 个查询；多源时必含至少 1 个跨篇 `compare`；支持 `find_entity`/`neighbors`/`relation`/`attribute`/`compare`/`path`（含 `predicate`/`directed`/`source_id`）/`subgraph`/`conflicts_and_uncertainties`，模板见 `assets/query-templates.json`）：

```bash
python3 "$SKILL_ROOT/scripts/query_graph.py" \
  --graph /app/output/knowledge-graph.json --queries /app/output/query-plan.json \
  --output /app/output/query-results.json --markdown /app/output/query-results.md
```

严禁手改 `query-results.json`；任何图谱修改后必须重跑以同步 `graph_sha256`。

### 阶段 5：导出、联合校验、组装原契约结果与终验

```bash
python3 "$SKILL_ROOT/scripts/export_graph.py" \
  --graph /app/output/knowledge-graph.json --output-dir /app/output --basename knowledge-graph

python3 "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/output/knowledge-graph.json --index /app/work/material-index.json \
  --candidates /app/work/alignment-candidates.json \
  --query-plan /app/output/query-plan.json --query-results /app/output/query-results.json \
  --case-id "$CASE_ID" --output /app/output/validation.json
```

（3 篇及以上链式合并时可重复传多个 `--candidates`。）接着撰写高质量的 `/app/work/answer-draft.json`：**必须用 `answer` 字段直接、逐条回答 `/input/task.md` 的全部问题，引用精确 `(source_id / paragraph_id)` 证据，概括跨篇对齐结论、数值/定性冲突与未报告边界**（若有自定义 `output_contract` 字段一并填入），然后自动组装并终验：

```bash
python3 "$SKILL_ROOT/scripts/assemble_result.py" \
  --case /input/case.json --graph /app/output/knowledge-graph.json \
  --query-results /app/output/query-results.json --graph-validation /app/output/validation.json \
  --output-dir /app/output --draft /app/work/answer-draft.json \
  --index /app/work/material-index.json --copy-index --output /app/output/result.json

python3 "$SKILL_ROOT/scripts/validate_result.py" \
  --case /input/case.json --result /app/output/result.json \
  --graph /app/output/knowledge-graph.json --query-results /app/output/query-results.json \
  --graph-validation /app/output/validation.json --output-dir /app/output \
  --output /app/output/result-validation.json
```

确认 `validation.json` 与 `result-validation.json` 均为 `valid=true` 后交付最终答复。

---

## 异常处置原则

- **材料缺失 / PDF 无法解析**：对可读来源建部分图谱，添加 `missing_material`/`parse_failure`，`status` 必须为 `partial`（全不可读则 `failed`/`unable_to_judge`），写清人工接管位置。
- **段落文本冲突**：保留双变体并记录 `source_conflict`；**同名异义**：`kept_distinct` + `identity` 冲突；**数值/结论冲突**：保留双方来源、条件与短引，不求平均不投票；**查询无结果**：保留 `not_reported_in_supplied_corpus` 与检索范围。
- **PNG 渲染失败**：仍交付 JSON/GraphML/Markdown/SVG 与查询报告并注明预览受限；**脚本连续两次同策略失败**：保留检查点，明确交付部分结果与失败原因。
