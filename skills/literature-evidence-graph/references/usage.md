# 调用指南、统一引擎与最小合成示例（v3.0）

## 1. 运行环境

- **核心依赖**：Python 3.9+ 标准库（零网络调用）。
- **可选后端**：`pymupdf`（SVG→PNG 高保真渲染 & PDF 解析）、`matplotlib` 3.x（PNG 备选）、`pypdf`（PDF 备选）。
- **路径约定**：

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

---

## 2. 推荐入口：2 命令统一引擎（`scripts/kg_engine.py`）

```bash
# 命令 1：索引多格式材料、自动预抽取种子、生成 case-brief.md 与分篇阅读单、写入早期 partial 检查点
python3 "$SKILL_ROOT/scripts/kg_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
# 非默认文件名可重复加 --material /input/paper-a.json --material /input/paper-b.json

# 命令 2：编写 /app/work/kg-spec.json 后，一步完成水合、引文校准、候选核验、增量合并、审计、查询、导出与终验
python3 "$SKILL_ROOT/scripts/kg_engine.py" build \
  --spec /app/work/kg-spec.json --case /input/case.json \
  --index /app/work/material-index.json --work /app/work --output /app/output
# 如在已有基础图谱上做增量更新，追加 --base-graph /input/existing-graph.json

# 可选命令 3：独立复验既有输出目录
python3 "$SKILL_ROOT/scripts/kg_engine.py" verify \
  --case /input/case.json --index /app/output/material-index.json --output /app/output
```

---

## 3. 单功能脚本模块化调用（按需单独调用）

全部底层脚本均可独立运行（`--help` 查看完整参数）：
- `material_index.py`：多格式来源登记与 DOI 隔离索引；
- `analyze_corpus.py`：生成 `corpus-digest.md`、`extraction-hints.json` 与分篇阅读单；
- `prepare_fragment.py`：元数据/SHA-256 水合与 Unicode/微米符号短引校准；
- `suggest_alignments.py`：8 信号跨篇候选生成、同名风险预警与预填引文模板；
- `merge_graphs.py`：N 篇链式增量合并（ID 零重编）；
- `audit_graph.py`：跨篇相反谓词、数值差异、未落地实体与转述误标审计；
- `query_graph.py`：8 类确定性查询与 Mermaid 报告；
- `export_graph.py`：GraphML / Markdown / SVG / PNG 导出；
- `validate_graph.py` / `assemble_result.py` / `validate_result.py`：图谱校验、契约组装与结果终验。

---

## 4. 查询类型与参数参考

查询计划根对象为 `{"queries": [...]}`（或在 `kg-spec.json` 的 `"queries"` 数组中直接声明），节点参数接受 `node_id`、精确规范名、`aliases` 或 `surface_forms`；命中多个节点返回 `ambiguous`。

| 类型 | 关键参数 | 返回内容 |
|---|---|---|
| `find_entity` | `name`（或 `type_filter`/`scope`）；可选 `exact`（默认 `true`）、`source_id` | 匹配节点、子图、关联冲突/不确定性与引文 |
| `neighbors` | `node`；可选 `direction`（`both`/`outgoing`/`incoming`）、`predicate`/`predicates`、`source_id`、`claim_type`、`evidence_strength` | 相邻边、两端节点、条件、关联冲突与引文 |
| `relation` | 至少一个：`subject`、`object`、`predicate`/`predicates`、`source_id`、`claim_type`、`evidence_strength` | 满足过滤条件的有向关系、条件与语句级引文 |
| `attribute` | `node`；可选 `attribute_name`、`source_id` | 来源与条件保留的属性值与对应属性引文 |
| `compare` | `node` 或 `nodes` 数组；可选 `predicate`/`predicates`、`source_id`、`claim_type` | 按来源分组（`by_source`）的跨篇关系与属性对照、对齐记录、`comparison_status`、关联冲突 |
| `path` | `from`、`to`；可选 `predicate`/`predicates`、`directed`（严格布尔，默认 `false`）、`max_depth`（1..10）、`max_paths`（1..100）、`source_id`、`claim_type` | 指定关系与来源范围内的最短路径、沿途边引文与子图 |
| `subgraph` | `node` 或 `nodes`；可选 `max_depth`（1..4，默认 2）、`directed`、`predicate`/`predicates`、`source_id`、`claim_type` | k 跳证据子图 |
| `conflicts_and_uncertainties` | 可选：`node`、`kind`、`source_id` | 全部匹配的冲突、不确定性与未合并对齐边界 |

---

## 5. 最小合成示例（仅为接口示意，非正式案例结果）

完整可运行的 3 篇增量更新样例见 `examples/synthetic-electrocatalysis-demo/`（运行 `python3 -B examples/synthetic-electrocatalysis-demo/run_demo.py`）。

### 示意输入（`/input/primary-material.json` 与 `/input/secondary-material.json`）

```json
{
  "source_id": "demo-a",
  "doi": "10.0000/synthetic-a",
  "title": "Synthetic paper A",
  "authors": ["Example Author A"],
  "paragraphs": [{"paragraph_id": "a-p1", "section": "Methods", "text": "Alpha is a method for classifying spectra. Alpha uses the Beta transform."}]
}
```

### 示意紧凑声明（`/app/work/kg-spec.json`）

```json
{
  "case_id": "synthetic-demo",
  "topic": "Synthetic spectra classification",
  "sources": {
    "demo-a": {
      "nodes": [
        {"id": "p-alpha", "type": "Method", "name": "Alpha", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha is a method for classifying spectra."}]},
        {"id": "p-beta", "type": "Method", "name": "Beta transform", "scope": "concept", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]}
      ],
      "edges": [
        {"id": "p-e1", "s": "p-alpha", "p": "uses", "o": "p-beta", "cond": "所供正文未报告", "claim": "author_result", "ev": [{"p": "a-p1", "q": "Alpha uses the Beta transform."}]}
      ]
    },
    "demo-b": {
      "nodes": [
        {"id": "s-alpha", "type": "Method", "name": "Alpha method", "scope": "concept", "aliases": ["Alpha"], "ev": [{"p": "b-p1", "q": "The Alpha method classifies spectra"}]}
      ],
      "edges": []
    }
  },
  "alignments": [
    {"primary": "p-alpha", "secondary": "s-alpha", "decision": "merged", "rationale": "两段合成文本均明确将 Alpha 定义为光谱分类通用方法。"}
  ],
  "queries": [
    {"query_id": "q1", "question": "Which node represents Alpha?", "type": "find_entity", "name": "Alpha"},
    {"query_id": "q2", "question": "What does Alpha use?", "type": "relation", "subject": "p-alpha", "predicate": "uses"},
    {"query_id": "q3", "question": "Compare Alpha across synthetic sources.", "type": "compare", "node": "p-alpha"}
  ],
  "answer": "【示意输出】示例完成 Alpha 概念对齐并验证 Alpha uses Beta transform (demo-a/a-p1)。"
}
```

---

## 6. 离线测试与同输入对照基准

```bash
python3 -B -m unittest discover -s "$SKILL_ROOT/tests" -p 'test_*.py' -v
python3 -B "$SKILL_ROOT/benchmarks/run_ablation.py"
```
