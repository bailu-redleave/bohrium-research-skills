# SUBMISSION — `multi-paper-synthesizer` (`v1.0.0`)

## 好任务（Problem Worth Solving）

多篇论文横向比较与整合中最常见的失效模式是：各篇论文用不同口径各自总结无法逐格对照；把 A 论文的指标张冠李戴到 B 论文；未检查任务、指标、单位、材料、目标污染物与预算口径就直接跨文求均值合并不同数据集或染料；以及只说“结论矛盾”却不归因到具体条件差异。

## 好作品（Architecture & Usage）

`multi-paper-synthesizer` 提供零外部依赖 Python 3.9+ 多文档统一字段对齐与六轴可比性门禁引擎（`scripts/synth_engine.py`）：

1. **`init`**：显式读取 `/input/comparison-workorder.json` 与全部语料文档，自动索引 `source_document_id` 与段落编号 `paragraph_id` 并记录不可变 SHA-256，输出 32 KB `corpus-digest.md`、`corpus-inventory.csv`、`comparison-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：执行 10 项确定性门禁——强制覆盖多篇文档（拒绝单篇摘要）、单元格强制绑定 `source_document_id` + `paragraph_id` + 单位口径且缺项显式标记 `not_reported`、定量整合前强制检验六轴可比性（`task`, `metric`, `units`, `material`, `pollutant`, `budget`）、严禁跨 `noncomparable_do_not_pool` 强行合并不同数据集/染料、冲突结论必须归因到具体条件差异、5 级无损原文引文精准绑定至所标示文档本身防串篇，并自动产出 `comparison-matrix.csv`、`cross-doc-findings.csv`、`comparability-gate.json`、`operations-log.json` 与独立核验脚本 `verify_comparison.py`。

## 好效果（Verification & Ablation Evidence）

通过全链路端到端单元测试（`tests/test_workflow.py`，含 `/input/comparison-workorder.json` 读取与 `verify_comparison.py` 独立复核）及 6 组确定性消融探针（`benchmarks/run_ablation.py`：单篇摘要冒充多文比较拦截、缺少六轴可比性维度拦截、跨不可比染料/数据集非法合并拦截、冲突结论缺少条件归因拦截、跨论文串篇引文拦截、未否定强行合并过宣称拦截）；所有本地示例均明确标注为合成演示数据，不冒充平台测评分数。
