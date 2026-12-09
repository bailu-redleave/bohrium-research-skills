---
name: scientific-sql-analyst
description: >-
  面向真实科研 SQLite 数据库与跨表数据集快照（含数据字典、外键与多表汇总），执行只读库表发现（mode=ro + PRAGMA query_only=ON）、DDL 与 NULL/唯一键画像、字段字典语义接地、真实只读 SELECT/WITH SQL 执行与逐题 CSV 结果落盘、一对多连接行数膨胀守卫、编码型字段误聚合拦截与数值复算核验，交付可独立复核的 executed-queries.sql、query_results/*.csv、schema-card.json、query-audit-log.json、reproduce_queries.py 与 result.json。绝不修改 /input/ 原始数据库，绝不手填未执行数字。
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib only (native sqlite3, zero external dependencies)"
---

# 科研数据库只读查询、跨表连接与防膨胀审计引擎（Scientific SQL Analyst v1.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读字典/Schema 编写查询与验证规格 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/sql_engine.py` 仅依赖 Python 3.9+ 标准库 `sqlite3`（首行 `sys.dont_write_bytecode = True`）。完整查询与跨表规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：只读库表发现、DDL/键约束画像与 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/sql_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **严格只读 Schema 与数据质量体检**：以 `mode=ro` + `PRAGMA query_only = ON` 挂载 `/input/` 全部 `.db`/`.sqlite`/`.sqlite3`（若仅有 `.csv`/`.tsv` 则在 `/app/work/csv_mirror.sqlite` 构建只读镜像，绝不动 `/input/`），提取全部 `CREATE TABLE` DDL、主键/外键、精确行数、NULL/空白计数、去重基数、唯一键候选与样例行，同时冻结 `/input/` 文件 SHA-256。
2. **全量字典与早期检查点**：输出含完整 `/input/case.json` 契约、数据字典与全表 Schema 的 `/app/work/corpus-digest.md`（32 KB 甜点区）、`/app/work/schema-card.md`、预填 `/app/work/sql-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：字段语义接地、跨表连接规划与只读 SQL 编写

精读 `/app/work/corpus-digest.md`、`/app/work/schema-card.md` 与 `/input/` 数据字典，基于 `/app/work/sql-spec.starter.json`（模板见 [assets/sql-spec-template.json](./assets/sql-spec-template.json)）编写 `/app/work/sql-spec.json`（额外契约字段入 `contract_fields`）及完整分析结论 `/app/work/answer.md`。

### 七条科研数据库查询与跨表分析保真红线（直接决定 40 分效果与 25 分增益）

1. **严守只读执行，绝不修改 `/input/`**：`queries[].sql` 仅允许 `SELECT` 或 `WITH ... SELECT`；严禁 `INSERT`/`UPDATE`/`DELETE`/`DROP`/`ALTER`/`PRAGMA` 写操作。
2. **所有数字必须由真实 SQL 执行产出，严禁手填**：每条查询由 `build` 直接在真实数据库上执行并导出 `/app/output/query_results/<query_id>.csv`，再将关键汇总数值写入 `verified_metrics[]` 双向校验零漂移。
3. **先建字段字典，严禁对编码型字段做 `AVG`/`SUM`**：在 `field_dictionary[]` 登记主键、编码型分类列（`aggregatable: false` / `semantic_role: "coded_categorical"`）与度量列单位；引擎自动拦截对编码列误用 `AVG()`/`SUM()`。
4. **严防一对多 `JOIN` 行数膨胀**：跨表关联前先核对连接键唯一性；若多表存在一对多关系，必须先在子查询/CTE 中按连接键预聚合（`GROUP BY`）再关联，并写清 `base_tables` 与 `join_keys`；`build` 自动审计结果行数是否超过基表行数。
5. **显式处理 `NULL`、重复记录与空结果**：在 SQL 中用 `COALESCE`/`IS NOT NULL`/`COUNT(DISTINCT ...)` 显式区分总行数与非空样本数，空结果集诚实报告 0 行而不补造。
6. **区分不同数据集变体与边界**：严格遵循输入快照版本（如 UCI Concrete/Iris bezdek/Wine 实际表名与行数），绝不套用旧占位样例数字或虚构外部授权声明。
7. **独立复跑留痕**：交付 `/app/output/executed-queries.sql`、`/app/output/query-audit-log.json` 与独立复核 CLI `/app/output/reproduce_queries.py`。

---

## 第三步：一键执行全部 SQL、导出结果 CSV 并完成八重审计（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/sql_engine.py" build \
  --spec /app/work/sql-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动执行全部只读查询、校验 8 重护栏、生成 `reproduce_queries.py` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`sql-analysis-report.md`、`executed-queries.sql`、`query_results/*.csv`、`schema-card.json`、`query-audit-log.json`、`reproduce_queries.py`、`validation.json`。**最终回复中直接给出逐题可执行 SQL、真实返回行数与关键数值汇总表、字段口径与跨表连接防膨胀说明、异常/NULL 披露及 `/app/output/` 文件清单。**
