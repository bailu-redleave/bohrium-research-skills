# 参赛提交说明 — 科研数据库查询与跨表分析（Scientific SQL Analyst v1.0）

## 1. 好任务

科研数据库查询与跨表分析中，通用 Agent 的高频错误不是写不出 SQL 语法，而是：跳过 Schema 与数据字典猜表名/列名、漏写连接条件或忽略一对多关系导致 `JOIN` 行数膨胀失真、把状态编码或 ID 当成数值做 `AVG`/`SUM` 聚合、交一段“看起来像 SQL 的文本”却未实际执行并把结果对上、甚至在写操作中污染源库。本作品通过纯 Python 标准库 `sqlite3` 只读挂载与八重确定性审计，确保每条 SQL 真执行、每张结果表可复算、每次跨表关联防膨胀。

## 2. 好作品

- **两步极简闭环（`init` → `build`）**：纯 Python 3.9+ 标准库 `sqlite3`（零外部依赖），原生支持 `.db`/`.sqlite`/`.sqlite3` 只读 URI 挂载（`mode=ro` + `PRAGMA query_only=ON`），并兼容 `.csv`/`.tsv` 只读工作区镜像。
- **核心能力与八重护栏**：
  1. 只读库表发现与 DDL/PK/FK/NULL/唯一键基数全量画像，冻结 `/input/` SHA-256 验证零篡改；
  2. 只读 SQL 守卫（仅放行 `SELECT`/`WITH`，拦截全部写/DDL 操作）；
  3. 现场实跑全部声明查询并逐题导出 `/app/output/query_results/<qid>.csv` + `executed-queries.sql`；
  4. 自动一对多 `JOIN` 行数膨胀监测 + 字段字典编码列防误聚合守卫（拦截对 `coded_categorical` 的 `AVG`/`SUM`）；
  5. `verified_metrics` 声称值 vs 真实 SQL 结果单元格逐项比对 + 独立复核 CLI `reproduce_queries.py`。

## 3. 好效果

在本地合成对照消融基准（`benchmarks/run_ablation.py`，与平台隐藏正式案例无关）中，6 组高频对抗故障（非只读 `DELETE` SQL、编码状态列误用 `AVG`、未预聚合一对多 `JOIN` 行数膨胀、声称指标与真实 SQL 结果漂移、SQL 语法/列名错误、篡改输入文件）全部实现 6/6 精准拦截；在真实临时 `.sqlite` 与 `examples/minimal-demo/` 双场景单测上均 `--strict` 零告警且 `reproduce_queries.py` 复核 `errors=0`。平台实际表现以官方 DeepSeek Harness 测评为准。
