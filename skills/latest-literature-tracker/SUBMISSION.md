# SUBMISSION — `latest-literature-tracker` (`v1.0.0`)

## 好任务（Problem Worth Solving）

科研文献追踪的核心难点不在“做一次检索”，而在“只把真正新增、更新或被撤稿/勘误的文献准确推给研究者，同时压住旧文献延迟入库误报、预印本与正式版重复推送以及重跑导致的二次提醒”。

## 好作品（Architecture & Usage）

`latest-literature-tracker` 提供纯 Python 3.9+ 标准库水位增量追踪与幂等提醒引擎（`scripts/tracker_engine.py`）：

1. **`init`**：全量盘点本地快照、Crossref/EuropePMC/出版商响应及增量导入状态，按 `DOI > arXiv（去版本号）> PMID > 规范化标题` 生成稳定去重键，自动串联预印本→正式版→修订/勘误/撤稿版本链（`VC_01`, ...），生成 32 KB `corpus-digest.md`、`snapshot-inventory.csv`、`tracker-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——ISO-8601 UTC 固定时间窗边界校验、前后水位标识（`prior_watermark_id -> current_watermark_id`）校验、100% 全记录增量分类（`new_discovery` / `delayed_index_catchup` / `version_update` / `erratum_or_retraction` / `already_seen_suppressed` / `duplicate_suppressed` / `out_of_scope_filtered` / `unreadable_quarantined`）、版本链防重复告警、已抑制条目零泄漏 + 撤稿/勘误强制升级、基于订阅+窗口+告警集合的 SHA-256 幂等重放键（`idempotency_key`）、5 级无损原文引文锚定、不可读文件隔离及反过度宣称门禁（不宣称实时远程覆盖、全球最新/首创完整性或伪造全文/引文状态），并自动生成 `incremental-diff.csv`、`version-chains.json`、`alert-digest.json`、`operations-log.json` 与独立回放校验脚本 `verify_increment.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`，含 Crossref/EuropePMC 格式解析与 `verify_increment.py` 独立回放）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：倒置时间窗拦截、未分类记录拦截、同版本链双重提醒拦截、已抑制旧条目泄漏告警拦截、漏报撤稿/勘误拦截、未否定实时全网覆盖过宣称拦截）；所有本地示例均明确标注为合成演示数据，不冒充平台测评分数。
