# SUBMISSION — `rq-driven-retriever` (`v1.0.0`)

## 好任务（Problem Worth Solving）

科研人员提出的复杂研究问题同时包含对象、机制、方法、时间范围、比较关系与证据要求。基础 Agent 往往直接拿整段描述做一轮关键词检索，既缺乏子问题拆解与前置依赖规划，也容易漏筛候选集、重复纳入同文多源导出、抹平冲突观点，且无法给出可复核的停止检索判据。

## 好作品（Architecture & Usage）

`rq-driven-retriever` 提供纯 Python 3.9+ 标准库两步检索规划与全量筛选引擎（`scripts/rq_search_engine.py`）：

1. **`init`**：全量盘点 `/input/` 全部文献与导出文件（JSON/JSONL/CSV/TSV/BibTeX/MD/TXT/PDF），基于 `DOI > arXiv > 规范化标题 > 文件路径` 生成稳定去重键并自动聚类重复导出，显式标注合成测试夹具（如 `search09`），输出 32 KB `corpus-digest.md`、`records-inventory.csv`、`rq-plan.starter.json` 及诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——六维结构化子问题拆解与受控同义/缩写/双语扩展、Kahn 拓扑排序查询 DAG 环路检测与前置/并行分层、100% 全记录筛选账本（`included`/`excluded`/`duplicate_merged`/`conflict_flagged`/`unreadable_quarantined`）、多轮边际收益轨迹、显式停止判据（`evidence_sufficient`/`marginal_gain_low`/`escalate_human`/`snapshot_exhausted`）、5 级无损原文引文锚定（`snap_quote_5level`）、重复聚类防双计、不可读文件隔离及从句否定感知的反过度宣称门禁（不宣称实时外网检索、全球召回或伪造人工终审），并自动生成 `screening-ledger.csv`、`query-plan-dag.json`、`operations-log.json` 与可独立运行校验脚本 `verify_search_plan.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路单元测试（`tests/test_workflow.py`，含 `verify_search_plan.py` 独立复核）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：DAG 循环依赖拦截、漏筛记录拦截、重复文献双计入拦截、非法/空停止条件拦截、伪造原文引文拦截、未否定实时全网召回过宣称拦截），本地示例均为显式标注的合成演示数据，不冒充平台正式测评分数。
