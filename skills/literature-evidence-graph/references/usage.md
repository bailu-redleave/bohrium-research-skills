# 调用与最小合成示例

## 运行环境

核心工作流及 GraphML、Markdown 和 SVG 只需要 Python 3.9 或更高版本的标准库。PNG 使用已安装的 PyMuPDF 渲染同一份 SVG，也可用 Matplotlib 3.x 生成。导出摘要中的 `preview_renderer` 记录实际后端。脚本接受显式输入和输出路径，校验或合并失败返回非零退出码。

评测时技能通常安装在 `/skills/weekly-skill`，输入在 `/input`，工作和最终结果分别在 `/app/work`、`/app/output`：

```bash
export SKILL_ROOT=/skills/weekly-skill
export CASE_ID='从case.json读取的实际case_id'
mkdir -p /app/work /app/output
```

本地使用其他安装目录时，只修改 `SKILL_ROOT` 和输入输出路径，不需要修改脚本。

## 标准调用

```bash
# 1. 索引实际论文段落
python "$SKILL_ROOT/scripts/material_index.py" \
  --input /input --output /app/work/material-index.json

# 2. Agent逐篇阅读并按assets/graph-schema.json写两个分篇图谱后，检查短引
python "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/work/primary-graph.json --index /app/work/material-index.json \
  --case-id "$CASE_ID" --allow-incomplete-corpus \
  --output /app/work/primary-validation.json
python "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/work/secondary-graph.json --index /app/work/material-index.json \
  --case-id "$CASE_ID" --allow-incomplete-corpus \
  --output /app/work/secondary-validation.json

# 3. 候选仅用于审读；Agent另写alignment-decisions.json
python "$SKILL_ROOT/scripts/suggest_alignments.py" \
  --primary /app/work/primary-graph.json --secondary /app/work/secondary-graph.json \
  --output /app/work/alignment-candidates.json

# 4. 增量合并
python "$SKILL_ROOT/scripts/merge_graphs.py" \
  --primary /app/work/primary-graph.json --secondary /app/work/secondary-graph.json \
  --decisions /app/work/alignment-decisions.json \
  --output /app/output/knowledge-graph.json

# 5. 执行查询并生成证据报告
python "$SKILL_ROOT/scripts/query_graph.py" \
  --graph /app/output/knowledge-graph.json --queries /app/output/query-plan.json \
  --output /app/output/query-results.json --markdown /app/output/query-results.md

# 6. 导出可读和可编辑图谱；需要PNG时加--require-png
python "$SKILL_ROOT/scripts/export_graph.py" \
  --graph /app/output/knowledge-graph.json --output-dir /app/output \
  --basename knowledge-graph

# 7. 图谱与查询联合校验（包括候选覆盖和查询重放）
python "$SKILL_ROOT/scripts/validate_graph.py" \
  --graph /app/output/knowledge-graph.json --index /app/work/material-index.json \
  --candidates /app/work/alignment-candidates.json \
  --query-plan /app/output/query-plan.json --query-results /app/output/query-results.json \
  --case-id "$CASE_ID" --output /app/output/validation.json

# 8. Agent按原output_contract写好result.json后，执行最终契约校验
python "$SKILL_ROOT/scripts/validate_result.py" \
  --case /input/case.json --result /app/output/result.json \
  --graph /app/output/knowledge-graph.json --query-results /app/output/query-results.json \
  --graph-validation /app/output/validation.json --output-dir /app/output \
  --output /app/output/result-validation.json
```

若材料使用非默认文件名，可重复传入 `--material /absolute/path.json`。这不会改变来源识别规则：段落仍须携带实际 `source_id`，或由该文件顶层 DOI 与 manifest 明确匹配。

## 查询参数

查询计划根对象为 `{"queries": [...]}`，每项必须有唯一 `query_id`、自然语言 `question` 和 `type`。节点参数可使用节点 ID、精确规范名或精确别名；多匹配会返回 `ambiguous`，不会任选其一。

| 类型 | 参数 | 返回内容 |
|---|---|---|
| find_entity | `name`；可选 `exact`（默认 true） | 名称或别名匹配的节点及证据 |
| neighbors | `node`；可选 `direction=both/outgoing/incoming`、`predicate`、`source_id` | 相邻边、两端节点、条件及证据 |
| relation | 至少一个 `subject`、`object`、`predicate`、`source_id`、`claim_type` | 满足过滤条件的有向关系 |
| attribute | `node`；可选 `attribute_name` | 来源和条件保留的属性值 |
| compare | `node` 或 `nodes` 数组；可选 `predicate` | 各来源相关关系、对齐记录及是否真正跨篇 |
| path | `from`、`to`，可选 `predicate`、`source_id`、`max_depth=3`、`max_paths=5`、`directed=false` | 在指定关系和来源内查找最短路径，返回沿途的节点、边和原文证据 |

每类查询可接受 `source_id` 限定来源。例如 `{"query_id":"q-local","question":"这篇论文报告了什么关系？","type":"relation","predicate":"uses","source_id":"paper-a"}`。将示例 ID 替换为实际材料的 ID。

`answered` 表示至少一个结构化命中。`not_reported_in_supplied_corpus` 附当前搜索范围。`ambiguous` 给出候选节点。`invalid_query` 使脚本以非零状态退出。跨篇对照须查看 `comparison_status`。部分对象未找到时，`incomplete_selection` 和 `missing_references` 说明缺口，即使命中了其他对象的关系。查询结果由脚本生成，图谱变更后重新执行。

关系与路径查询的顶层短引来自实际命中边。属性短引来自属性的 `evidence`，来源须对应属性的 `source_id`。节点全集和对齐记录用于解释子图，其中的其他来源不会计为本次关系的支持来源。旧属性缺短引时结果明确标记 `attribute_evidence_missing`。路径只重建请求数量的最短路径。

## 最小合成输入（仅为接口示例）

以下两段文字是为说明接口而构造的虚拟材料，不是真实论文、正式测试案例或预生成答案。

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

示例对齐决定必须引用两篇原文；下面的理由只适用于这段明确描述同一虚拟方法的文字，不能作为真实论文的通用合并依据：

```json
{
  "decisions": [
    {
      "secondary_node_id": "s-alpha",
      "primary_node_id": "p-alpha",
      "decision": "merged",
      "rationale": "合成示例中两者均被定义为用于光谱分类的 Alpha 通用方法，且不涉及具体模型实例。",
      "evidence": [
        {"source_id": "demo-a", "paragraph_id": "a-p1", "section": "Methods", "quote": "Alpha is a method for classifying spectra.", "strength": "direct"},
        {"source_id": "demo-b", "paragraph_id": "b-p1", "section": "Methods", "quote": "The Alpha method classifies spectra", "strength": "direct"}
      ]
    }
  ]
}
```

示例查询计划：

```json
{
  "queries": [
    {"query_id": "q1", "question": "Which node represents Alpha?", "type": "find_entity", "name": "Alpha", "exact": true},
    {"query_id": "q2", "question": "What relations are attached to Alpha?", "type": "neighbors", "node": "p-alpha", "direction": "both"},
    {"query_id": "q3", "question": "What do both synthetic sources say about Alpha?", "type": "compare", "node": "p-alpha"}
  ]
}
```

**示意输出（仅展示接口，不是实际运行结果）**：

```json
{
  "case_id": "synthetic-demo",
  "status": "success",
  "answer": "示例图谱包含Alpha的概念对齐；所有陈述仍按demo-a和demo-b分别溯源。",
  "sources": [{"source_id": "demo-a"}, {"source_id": "demo-b"}],
  "graph": {"nodes": "完整节点数组", "edges": "完整边数组"},
  "queries": ["q1的实际执行结果", "q2的实际执行结果", "q3的实际执行结果"],
  "uncertainties": [],
  "change_records": ["实际合并与新增记录"],
  "artifacts": ["knowledge-graph.json", "knowledge-graph.graphml", "query-results.json"],
  "validation": {"valid": true}
}
```

真实运行时，`graph` 和 `queries` 必须是完整对象或数组，不能使用上述省略占位字符串；字段名和类型最终以 `/input/case.json` 的原 `output_contract` 为准。

## 单元自查

```bash
python -m unittest discover -s "$SKILL_ROOT/tests" -p 'test_*.py' -v
```

测试在临时目录构造合成材料，检查 DOI 文档边界、冲突文本双版本、正常与一对多对齐、实例和 scope 保护、错误短引、元数据串用、查询无命中/歧义/篡改、最短路径、导出、图谱哈希及非默认输出契约，不读取正式案例，也不生成正式测试答案。
