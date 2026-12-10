# SUBMISSION — `multi-db-lit-retriever` (`v1.0.0`)

## 好任务（Problem Worth Solving）

多数据库联合检索中，基础 Agent 往往用同一套未经语法适配的查询词简单拼接 Crossref、EuropePMC 与出版商返回结果，既未做跨库 DOI 归并去重与重叠分析，也常混淆全文与仅摘要/元数据条目，并忽略本地增量导入状态边界甚至虚报在线实时全库检索。

## 好作品（Architecture & Usage）

`multi-db-lit-retriever` 提供零外部依赖 Python 3.9+ 多数据库联合检索与跨源归并引擎（`scripts/lit_search_engine.py`），自动盘点本地文献、Crossref/EuropePMC/出版商响应快照、保留引文图与本地增量导入状态，记录分库语法适配（`provider_queries[]`）与多轮扩展查询（`query_rounds[]`），输出严格 DOI 去重排序表（`ranked-candidates.csv`）、跨库重叠矩阵（`provider-overlap-matrix.csv`）、5 级无损原文锚定与防远程实时/全球新颖性夸大门禁，以及独立核验脚本 `verify_lit_search.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`）与 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`，拦截空查询式、遗漏本地导入状态快照、跨库重复 DOI、非连续排序、伪造原文短引及未否定远程实时/全球最新过宣称），本地演示均为合成夹具。
