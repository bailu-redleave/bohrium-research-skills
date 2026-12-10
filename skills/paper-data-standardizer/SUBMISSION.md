# SUBMISSION — `paper-data-standardizer` (`v1.0.0`)

## 好任务（Problem Worth Solving）

从多篇科研论文抽取出的定量数据表常存在列名不一、复合单位/数量级前缀混杂、未知单位、重复抽取与不同实验条件混排以及跨来源数值冲突。基础 Agent 往往直接覆盖原值、把未知单位强行换算、误将不同实验条件合并去重，或用平均/覆盖掩盖科学冲突。

## 好作品（Architecture & Usage）

`paper-data-standardizer` 提供零外部依赖 Python 3.9+ 规则编号文献数据清洗与标准化引擎（`scripts/paper_clean_engine.py`）：

1. **`init`**：全量盘点 `/input/` 文献抽取表与原文文本/PDF，生成 32 KB `corpus-digest.md`、`raw-rows-inventory.csv`、`clean-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性清洗治理门禁——带优先级编号规则库（`R01..Rk`）、100% 行级身份与原值/原单位保留、线性单位换算算术精确核验（`raw * factor + offset == normalized`）、缺值与未知单位强制保持空值不伪造、上下文绑定去重门禁（严禁将不同 `source_paper_id` 或不同 `condition_context` 的记录误合并为 `duplicate_extraction`）、未知单位与科学冲突强制入人工复核队列（`human-review-queue.csv`）、5 级无损原文引文锚定及反过度宣称门禁（不把格式夹具宣称为原作者原始实验数据，不把字面单位换算宣称为科学冲突裁决），并自动产出 `cleaned-table.csv`、`row-change-log.csv`、`human-review-queue.csv`、`unit-conversion-rules.json`、`operations-log.json` 与独立核验脚本 `verify_paper_cleaning.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含 `verify_paper_cleaning.py` 独立复核）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：引用未定义规则编号拦截、未知单位伪造换算值拦截、单位换算算术错误拦截、跨不同实验条件非法合并拦截、科学冲突漏入人工复核队列拦截、未否定“换算解决科学冲突”过宣称拦截）；所有本地演示数据均明确标注为合成示例，不冒充平台测评分数。
