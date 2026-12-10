# SUBMISSION — `academic-lit-retriever` (`v1.0.0`)

## 好任务（Problem Worth Solving）

学术文献检索中，通用 Agent 常直接用单一宽泛词返回未经去重的拼凑列表，忽略 Crossref/EuropePMC/出版商元数据快照与保留引文图之间的重复 DOI 归并、混淆本地全文与仅摘要/引文图条目、无视增量导入状态边界，并虚报“在线实时全库检索覆盖”或“全球最新无遗漏”。

## 好作品（Architecture & Usage）

`academic-lit-retriever` 提供零外部依赖 Python 3.9+ 多轮文献检索、DOI 去重排序与引文图溯源引擎（`scripts/lit_search_engine.py`）：

1. **`init`**：全量盘点 `/input/` 真实科学文献、Crossref/EuropePMC/出版商响应快照、保留引文图与本地增量导入状态，自动提取 DOI 与来源类型，输出 32 KB `corpus-digest.md`、`inputs-inventory.csv`、预填 `lit-search-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行确定性门禁——多轮查询与同义词/引文滚雪球留痕（`query_rounds[]`）、100% 本地来源与增量导入状态建账、跨库 DOI 严格去重与连续排序（`ranked-candidates.csv`）、`full_text_local`/`abstract_or_metadata_only`/`reference_graph_only` 可得性诚实标注、5 级无损原文回贴、子句级防夸大门禁（拦截未否定远程实时覆盖、全球新颖性/最新发表无遗漏与伪造全文/状态宣称）以及独立核验脚本 `verify_lit_search.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含 Crossref/EuropePMC/增量导入状态合成夹具与 `verify_lit_search.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：空查询式拦截、遗漏本地快照/导入状态拦截、跨库重复 DOI 拦截、排序序号不连续拦截、伪造原文引文拦截、未否定远程实时/全球最新过宣称拦截），本地演示均标为合成夹具。
