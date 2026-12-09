# 科研数据库只读查询与跨表分析规范（Domain Rules）

## 1. 只读挂载与源库不可变原则
- 所有 `.db`/`.sqlite`/`.sqlite3` 数据库均以只读 URI（`mode=ro`）加 `PRAGMA query_only = ON` 打开，严禁执行任何 DML/DDL 语句（`INSERT`/`UPDATE`/`DELETE`/`DROP`/`ALTER`/`CREATE`/`ATTACH`/`VACUUM`）。
- 若输入为多张 `.csv`/`.tsv`，在 `/app/work/csv_mirror.sqlite` 构建隔离镜像，`/input/` 文件 SHA-256 保持 100% 不变。

## 2. 防止一对多 `JOIN` 行数膨胀
- 在关联主表 `A` 与明细表 `B`（1:N）前，必须先检查 `schema-card.md` 中 `is_unique_key_candidate` 与 `distinct_count`。
- 若需按主表粒度统计或拼接，应先在 CTE 中对 `B` 按外键 `GROUP BY` 聚合为 1:1 派生表，再 `LEFT JOIN` 主表 `A`；若结果行数超过基表行数且未显式声明 `allow_row_expansion: true`，`build` 将自动触发 `join_inflation_guard` 告警。

## 3. 编码型字段与 `NULL` 处理
- 标识符（`sample_id`）及状态编码列（如 `status_code = 1/2/3`、`class_id`）在 `field_dictionary[]` 标记 `aggregatable: false`，严禁施加 `AVG()`/`SUM()`。
- 统计聚合时同时报告 `COUNT(*)` 与 `COUNT(metric_col)`，显式揭示 `NULL` 缺失量。
