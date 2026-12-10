# SUBMISSION — `citation-snowball-tracer` (`v1.0.0`)

## 好任务（Problem Worth Solving）

仅靠关键词检索容易遗漏奠基性原始方法、种子论文的后续改进与质疑，以及不直接引用但同属方法脉络的平行工作。现有 Agent 在引文追踪中常出现方向错乱、只展一层、编造多跳引文路径、将预印本/会议版/期刊版重复计入清单或把高被引不相关文献当成关键关联。

## 好作品（Architecture & Usage）

`citation-snowball-tracer` 提供零外部依赖 Python 3.9+ 引文滚雪球追踪、跨版本身份归一与确定性 BFS 路径核验引擎（`scripts/citation_engine.py`）：

1. **`init`**：全量盘点 `/input/` 保留引文图与 Crossref/EuropePMC/出版商响应，基于 `DOI > arXiv（去版本号）> 规范化标题` 聚类候选跨版本同一论文，并自动提示多 DOI 同名歧义（`possible_homonym_check`），输出 32 KB `corpus-digest.md`、`nodes-inventory.csv`、`citation-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——种子论文锚定、有向且带数据源出处的引文/关联边表（`backward_reference` / `forward_citation` / `co_citation` / `bibliographic_coupling` / `method_or_dataset_link`）、确定性 BFS 最短路径计算与多跳证据链逐跳校验、跨版本合并防双计、节点角色与方法相关性依据（区分奠基/改进/质疑/平行/桥接/噪声）、多跳停止条件与引文覆盖缺口披露、5 级无损原文引文锚定、不可读文件隔离及反过度宣称门禁（不宣称实时远程覆盖、全球最新/首创或伪造全文/引文状态），并自动产出 `citation-edges.csv`、`citation-paths.json`、`operations-log.json` 与独立核验脚本 `verify_citation_graph.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`，含 `verify_citation_graph.py` 独立回放）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：缺少数据源出处的引文边拦截、伪造多跳引文路径拦截、合并别名重复计入拦截、缺失停止条件拦截、伪造原文引文拦截、未否定实时全网引文覆盖过宣称拦截）；所有本地演示数据均明确标注为合成示例，不冒充平台测评分数。
