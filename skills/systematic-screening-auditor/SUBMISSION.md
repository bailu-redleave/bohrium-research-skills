# SUBMISSION — `systematic-screening-auditor` (`v1.0.0`)

## 好任务（Problem Worth Solving）

系统性文献筛选的可信度取决于全流程可复核：标准版本固定、去重有据可查、每条排除均有明确理由码与原文片段、双人独立判断分歧留痕仲裁，且 PRISMA 各环节条目数严密闭合。基础 Agent 往往用“不相关”敷衍排除、双计入重复导出、掩盖分歧或出现总条目数前后对不上的硬伤。

## 好作品（Architecture & Usage）

`systematic-screening-auditor` 提供零外部依赖 Python 3.9+ PRISMA 闭环筛选与双人仲裁引擎（`scripts/screening_audit_engine.py`）：

1. **`init`**：全量盘点 `/input/` 题录与文献导出，按 `DOI > arXiv > 规范化标题` 自动聚类重复记录并显式标注合成测试夹具（如 `search09`），生成 32 KB `corpus-digest.md`、`records-inventory.csv`、`screening-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——版本化检索协议与排除理由码词典（`EX_POP`/`EX_INT`/`EX_OUT`/`EX_DESIGN`/`EX_LANG`/`EX_DUP`/`EX_NO_DATA`）、100% 全记录筛选与拦截空泛“不相关”理由、PRISMA 两阶段条目数精确闭合校验（`identified - duplicates_removed - unreadable == screened == included + excluded + pending_human_confirmation`）、同重复簇防双计入、双人分歧强制进入 `arbitration-log.csv` 留痕仲裁、5 级无损原文片段锚定及反过度宣称门禁（不宣称实时联网检索、全球召回或伪造人工专家终审），并自动产出 `prisma-flow.json`、`screening-decisions.csv`、`arbitration-log.csv`、`operations-log.json` 与独立复核脚本 `verify_prisma_screening.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含 `search09` 夹具识别与 `verify_prisma_screening.py` 独立复核）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：空泛“irrelevant”理由拦截、未定义排除理由码拦截、PRISMA 条目数不闭合拦截、重复簇双计入拦截、双人分歧缺少仲裁日志拦截、未否定实时全网召回过宣称拦截）；所有本地演示数据均明确标注为合成示例，不冒充平台测评分数。
