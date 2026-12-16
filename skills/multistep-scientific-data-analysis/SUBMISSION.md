# 多步骤科研数据分析

## 好任务

先读数据字典和交付清单，明确主表的一行代表什么、哪些表需要连接、哪些问题独立作答。按清洗、分析、回填的顺序安排依赖，保留每一步的依据。

## 好作品

清洗步骤、联表基数和分析子集写在同一份规格里。行去向、样本数和单位逐步记录。报告从指标表读取计算值，在回填表中保留原值与显示精度。

- 先看 `stage-checkpoints.json`，用 `row-lineage.csv`、`cleaning-ledger.csv` 和 `join-audit.json` 核对删行、重键、未匹配和未使用的右表记录。
- 逐项比较 `analysis-samples.csv`、`descriptive-summary.csv`、`stats-summary.csv` 和 `sensitivity-summary.csv`。查看 `data-dictionary.csv` 中派生字段及联表字段的单位。
- 从 `analysis-report.md` 抽取一个数，在 `report-bindings.csv` 找到键、精度和来源值，再查 `metrics-registry.json`。复跑脚本会逐份比较分析产物。

## 好效果

明细查询声明 compare_rows 后，即使行数和均值一致，也能在完整结果中定位错配。核对 metric-reconciliation.json 的差异条数及主表记录序号。

可以从报告中的一个数追溯到分析、样本和来源记录。移动材料后仍能复现清洗表、指标和报告。严格模式将列名错误和不符合声明的联表返回给调用方。

[合成示例](examples/minimal-demo/README.md)可以在本地复查。合成剂量表共 15 行。两条对照组记录的数值相同，缺少试件编号，示例保留两行。响应值 45 被标记，主分析仍使用全部观察，另列敏感性结果。

## 边界与验收

在 `compare_metrics` 逐列对应单行 SQL 结果和指标键。空值或多行保留待核状态。联表遇到重复键时，仍可从独立来源执行不依赖主表的统计。
