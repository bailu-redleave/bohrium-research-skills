# SUBMISSION — `thesis-chapter-architect` (`v1.0.0`)

## 好任务（Problem Worth Solving）

学位论文与长文档分章节写作和持续修订中，基础 Agent 往往只输出泛泛修改建议而非可直接继续编辑的章节稿，或者在改写一处术语、符号、编号后遗漏其他章节的联动更新，更常见的是大段重写篡改作者原意、虚构不存在的参考文献或数据，以及把分章节工作稿误宣称为“已完成整篇定稿学位论文”。

## 好作品（Architecture & Usage）

`thesis-chapter-architect` 提供零外部依赖 Python 3.9+ 学位论文分章修订与跨章一致性引擎（`scripts/thesis_engine.py`，原生兼容 `/input/organizer-edit-workorder.json`）：

1. **`init`**：全量盘点 `/input/` 分章节工作稿、提纲、参考文献与 `organizer-edit-workorder.json`，自动提取章节标题、图表/公式交叉引用、引文标记与字数，输出 32 KB `corpus-digest.md`、`chapters-inventory.csv`、预填 `thesis-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——100% 覆盖 `organizer-edit-workorder.json` 修改目标、100% 盘点输入章节与材料、跨章术语表/符号表/编号交叉引用台账（`consistency-registry.json`）、真正落盘可编辑修订章节（`/app/output/chapters/`）并自动扫描拦截残留旧术语变体、保留作者原意的局部最小差异台账（`chapter-diffs.csv` + 原句 5 级无损回贴）、论断-文献-原文 5 级无损溯源（`claim-source-map.csv`）、缺损与冲突显式入队待作者确认（`author_confirmation_items[]`）、子句级否定感知防夸大门禁（禁止把分章工作稿宣称为完整定稿学位论文或在线联网补文献）、不可读文件隔离及独立核验脚本 `verify_thesis_revision.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含 `organizer-edit-workorder.json` 与双章工作稿合成夹具及 `verify_thesis_revision.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：漏掉工单修改目标拦截、残留旧术语变体跨章泄露拦截、未输出真实可编辑章节文件拦截、伪造修改前原句拦截、伪造原文引文支撑拦截、未否定“完整学位论文定稿/联网查文献”过宣称拦截），所有本地演示均明确标为合成示例，不冒充平台评测分数。
