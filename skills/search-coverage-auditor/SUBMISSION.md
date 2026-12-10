# SUBMISSION — `search-coverage-auditor` (`v1.0.0`)

## 好任务（Problem Worth Solving）

评估文献检索覆盖率与遗漏原因时，通用 Agent 往往只给出笼统的“可能漏掉一些非英语或最新文献”式空话，既不能基于本地文献、Crossref/EuropePMC/出版商响应快照与保留引文图量化基准查询的真实漏检，也未区分同义词漏检、数据库盲区与本地增量导入截断，甚至虚报远程在线全库覆盖率。

## 好作品（Architecture & Usage）

`search-coverage-auditor` 提供零外部依赖 Python 3.9+ 检索覆盖率审计与遗漏根因分析引擎（`scripts/lit_search_engine.py`）：全量盘点 `/input/` 本地科学文献、跨库快照、保留引文图与本地增量导入状态，记录基准轮与补救轮查询命中变化（`query_rounds[]`），输出严格 DOI 去重召回清单（`ranked-candidates.csv`）、结构化遗漏根因与补救动作台账（`coverage-omission-ledger.csv`）、5 级无损原文锚定、防远程实时/全球完备性过宣称门禁及独立核验脚本 `verify_lit_search.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`）与 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`，拦截空查询式、遗漏本地导入状态快照、重复 DOI、非连续排序、伪造原文短引及未否定远程实时/全球完备性过宣称），本地演示均为合成夹具。
