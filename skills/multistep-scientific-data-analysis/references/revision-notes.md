# 本地修订说明

## 独立数据与核对

在 sql_queries 中用 compare_metrics 将单行查询的列名映射到指标键，例如 {"n":"n_rows_raw","avg_y":"D.y.mean"}。查 metric-reconciliation.json 逐项核实，分组查询只展示。独立分析可用 source_file 或 independent_file，按 analysis-inputs.json 复核各自样本量和哈希。主表联接失败时，依赖该表的分析挂起。敏感性表区分完整观测与去除标记后的样本量。

## 3.4.0

在 `compare_metrics` 逐列对应单行 SQL 结果和指标键。空值或多行保留待核状态。联表遇到重复键时，仍可从独立来源执行不依赖主表的统计。

保留 27 条记录，只改变数据库中一个值，检查行数相符、均值冲突。另用含重复键的联表核查独立数据的分母与文件摘要。

## 3.4.1

明细查询声明 compare_rows 后，即使行数和均值一致，也能在完整结果中定位错配。核对 metric-reconciliation.json 的差异条数及主表记录序号。
