# 调用指南、查询参数与最小合成示例

## 1. 运行环境

- **核心依赖**：Python 3.9+ 标准库（零网络调用）。
- **可选后端**：`pymupdf`（SVG→PNG 高保真渲染 & PDF 解析）、`matplotlib` 3.x（PNG 备选渲染）、`pypdf`（PDF 备选解析）。
- **路径约定**：

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
export CASE_ID="从 /input/case.json 读取的实际 case_id"
mkdir -p /app/work /app/output
```

---

## 2. 完整五阶段标准命令

```bash
# 阶段 1：一键索引、语料信号分析、契约解析与 partial 检查点
python3 "$SKILL_ROOT/scripts/bootstrap_case.py" \
  --case /input/case.json --input /input --work /app/work --output /app/output
# 如材料文件名非默认，追加多个 --material /input/paper-a.json --material /input/paper-b.json

# 阶段 2：逐篇编写精简草稿 draft-<SID>.json 后，水合元数据、校准引文并校验
python3 "$SKILL_ROOT/scripts/prepare_fragment.py" \
  --draft /app/work/draft-paper-a.json --index /app/work/material-index.json \
  --source-id paper-a --case-id "$CASE_ID" --sync-index-issues \
  --output /app/work/graph-paper-a.json
python3 "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/work/graph-paper-a.json --index /app/work/material-index.json \
  --case-id "$CASE_ID" --allow-incomplete-corpus \
  --output /app/work/val-paper-a.json

python3 "$SKILL_ROOT/scripts/prepare_fragment.py" \
  --draft /app/work/draft-paper-b.json --index /app/work/material-index.json \
  --source-id paper-b --case-id "$CASE_ID" --sync-index-issues \
  --output /app/work/graph-paper-b.json
python3 "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/work/graph-paper-b.json --index /app/work/material-index.json \
  --case-id "$CASE_ID" --allow-incomplete-corpus \
  --output /app/work/val-paper-b.json

# 阶段 3：生成多信号候选、审读表与预填引文模板 -> 审读保存 alignment-decisions.json -> 增量合并并审计
python3 "$SKILL_ROOT/scripts/suggest_alignments.py" \
  --primary /app/work/graph-paper-a.json --secondary /app/work/graph-paper-b.json \
  --hints /app/work/extraction-hints.json \
  --output /app/work/alignment-candidates.json \
  --review-md /app/work/alignment-review.md \
  --template-out /app/work/alignment-decisions.template.json

python3 "$SKILL_ROOT/scripts/merge_graphs.py" \
  --primary /app/work/graph-paper-a.json --secondary /app/work/graph-paper-b.json \
  --decisions /app/work/alignment-decisions.json \
  --output /app/output/knowledge-graph.json \
  --audit-output /app/work/graph-audit.json \
  --audit-md /app/work/graph-audit.md

# （若有第 3 篇论文，以已合并图谱为 --primary、第 3 篇为 --secondary 重复阶段 3）

# 阶段 4：执行查询计划（至少 3 个查询，多源时含至少 1 个跨篇 compare）
python3 "$SKILL_ROOT/scripts/query_graph.py" \
  --graph /app/output/knowledge-graph.json \
  --queries /app/output/query-plan.json \
  --output /app/output/query-results.json \
  --markdown /app/output/query-results.md

# 阶段 5：导出、联合校验、组装 result.json 与最终契约校验
python3 "$SKILL_ROOT/scripts/export_graph.py" \
  --graph /app/output/knowledge-graph.json --output-dir /app/output --basename knowledge-graph

python3 "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/output/knowledge-graph.json --index /app/work/material-index.json \
  --candidates /app/work/alignment-candidates.json \
  --query-plan /app/output/query-plan.json --query-results /app/output/query-results.json \
  --case-id "$CASE_ID" --output /app/output/validation.json

python3 "$SKILL_ROOT/scripts/assemble_result.py" \
  --case /input/case.json --graph /app/output/knowledge-graph.json \
  --query-results /app/output/query-results.json --graph-validation /app/output/validation.json \
  --output-dir /app/output --draft /app/work/answer-draft.json \
  --index /app/work/material-index.json --copy-index \
  --output /app/output/result.json

python3 "$SKILL_ROOT/scripts/validate_result.py" \
  --case /input/case.json --result /app/output/result.json \
  --graph /app/output/knowledge-graph.json --query-results /app/output/query-results.json \
  --graph-validation /app/output/validation.json --output-dir /app/output \
  --output /app/output/result-validation.json
```

---

## 3. 查询类型与参数参考

查询计划根对象为 `{"queries": [...]}`，每项必须包含唯一 `query_id`、自然语言 `question` 与 `type`。节点参数接受 `node_id`、精确 `canonical_name`、`aliases` 或 `surface_forms`；若命中多个节点返回 `ambiguous` 与候选列表。

| 类型 | 关键参数 | 返回内容 |
|---|---|---|
| `find_entity` | `name`（或 `type_filter`/`scope`）；可选 `exact`（默认 `true`）、`source_id` | 匹配节点、子图摘要、关联冲突/不确定性与引文 |
| `neighbors` | `node`；可选 `direction`（`both`/`outgoing`/`incoming`）、`predicate`/`predicates`、`source_id`、`claim_type`、`evidence_strength` | 相邻边、两端节点、条件、关联冲突与引文 |
| `relation` | 至少一个：`subject`、`object`、`predicate`/`predicates`、`source_id`、`claim_type`、`evidence_strength` | 满足过滤条件的有向关系、条件与语句级引文 |
| `attribute` | `node`；可选 `attribute_name`、`source_id` | 来源与条件保留的属性值及其对应属性引文 |
| `compare` | `node` 或 `nodes` 数组；可选 `predicate`/`predicates`、`source_id`、`claim_type` | 按来源分组（`by_source`）的跨篇关系与属性对照、对齐记录、`comparison_status`、关联冲突/不确定性 |
| `path` | `from`、`to`；可选 `predicate`/`predicates`、`directed`（严格布尔，默认 `false`）、`max_depth`（1..10，默认 3）、`max_paths`（1..100，默认 5）、`source_id`、`claim_type` | 指定关系与来源范围内的全部最短路径、沿途边引文及子图 |
| `subgraph` | `node` 或 `nodes`；可选 `max_depth`（1..4，默认 2）、`directed`、`predicate`/`predicates`、`source_id`、`claim_type` | 以种子节点为中心的 k 跳证据子图 |
| `conflicts_and_uncertainties` | 全部可选：`node`、`kind`、`source_id` | 全部匹配的冲突、不确定性与未合并对齐边界记录 |

### 查询返回状态说明

- `answered`：至少命中 1 条结构化结果，附 `subgraph`、`evidence`、`evidence_summary`、`related_conflicts`、`related_uncertainties`、`answer_summary`。
- `not_reported_in_supplied_corpus`：在所供图谱/语料范围内无命中，附 `search_scope`（仅表示所供语料未报告，不代表现实中不存在）。
- `ambiguous`：名称命中多个节点，附 `candidates` 列表；改用明确 `node_id` 重跑。
- `invalid_query`：参数不合法，脚本以非零状态码退出。

---

## 4. 最小合成示例（仅为接口演示，非正式测试案例）

以下构造的两段虚拟材料仅用于展示完整接口与输出格式；更完整的 3 篇增量更新可运行演示见 `examples/synthetic-electrocatalysis-demo/`。

### 示意输入

`/input/primary-material.json`：

```json
{
  "source_id": "demo-a",
  "doi": "10.0000/synthetic-a",
  "title": "Synthetic paper A",
  "authors": ["Example Author A"],
  "paragraphs": [
    {
      "paragraph_id": "a-p1",
      "section": "Methods",
      "text": "Alpha is a method for classifying spectra. Alpha uses the Beta transform."
    }
  ]
}
```

`/input/secondary-material.json`：

```json
{
  "source_id": "demo-b",
  "doi": "10.0000/synthetic-b",
  "title": "Synthetic paper B",
  "authors": ["Example Author B"],
  "paragraphs": [
    {
      "paragraph_id": "b-p1",
      "section": "Methods",
      "text": "The Alpha method classifies spectra in this synthetic study."
    }
  ]
}
```

### 示意对齐决策（节选）

```json
{
  "decisions": [
    {
      "primary_node_id": "p-alpha",
      "secondary_node_id": "s-alpha",
      "decision": "merged",
      "rationale": "两段合成文本均明确将 Alpha 定义为用于光谱分类的通用方法，不涉及具体模型实例。",
      "evidence": [
        {"source_id": "demo-a", "paragraph_id": "a-p1", "section": "Methods", "quote": "Alpha is a method for classifying spectra.", "strength": "direct"},
        {"source_id": "demo-b", "paragraph_id": "b-p1", "section": "Methods", "quote": "The Alpha method classifies spectra", "strength": "direct"}
      ]
    }
  ],
  "conflicts": []
}
```

### 示意输出（仅为示意，非正式案例结果）

```json
{
  "case_id": "synthetic-demo",
  "status": "success",
  "answer": "【示意输出】构建了涵盖 demo-a 与 demo-b 的证据图谱，完成 Alpha 概念对齐并保留各来源独立关系与逐字短引。",
  "sources": [{"source_id": "demo-a"}, {"source_id": "demo-b"}],
  "graph": {"schema_version": "1.0", "nodes": ["...完整节点数组..."], "edges": ["...完整边数组..."]},
  "queries": ["...query_graph.py 实跑返回的完整查询结果数组..."],
  "uncertainties": [],
  "change_records": ["...增量合并与新增日志..."],
  "artifacts": ["knowledge-graph.json", "knowledge-graph.graphml", "knowledge-graph.md", "knowledge-graph.svg", "query-results.json", "query-results.md", "validation.json", "material-index.json"],
  "validation": {"valid": true}
}
```

---

## 5. 离线单元测试

```bash
python3 -B -m unittest discover -s "$SKILL_ROOT/tests" -p 'test_*.py' -v
```
