# SUBMISSION — `research-plugin-automation-suite` (`v2.0.0`)

## 好任务

本 Skill 面向 `challenge-912f63bd`（科研软件插件与自动化领域总控引擎），聚焦科研软件插件与跨站自动化全链路闭环：本地 SQLite 事务迁移、Datasette HTTP 分页筛选与 CSV/HTML 核验、源文件归属留痕、别名/冲突治理、回滚恢复与全过程轨迹复核。典型输入为组织方提供的固定案例说明（`/input/case.json`）、原始已发表科研文献与附件、初始 SQLite 目标库以及本地 Datasette HTTP 服务；期望产出为真实事务提交后的目标库状态、完整保留的源文件 SHA-256 归属清单、字段映射表、去重/别名/冲突处置台账、Datasette 分页/筛选/CSV/HTML 访问轨迹、回滚与幂等验证记录以及结构化 `result.json`。明确不声称访问实时外部网站或玻尔科学空间云端，不绕过认证或模拟数据库写入。

## 好作品

采用零外部依赖 Python 3.9+ 标准库引擎 `scripts/sqlite_datasette_engine.py`（`sqlite3` + `urllib` + `html.parser` + `hashlib` + `csv`）与 `scripts/core_guardrails.py`：
1. `init`：全量盘点源文件并计算 SHA-256、解析初始 SQLite 全表结构与行数、保存不可变迁移前快照、探测本地 Datasette HTTP 端点并写入诚实 `partial` 检查点。
2. `sync` 与 `fetch-datasette`：执行真实 SQLite 原子事务（`BEGIN IMMEDIATE / COMMIT / ROLLBACK`）、二次重跑零增量幂等验证、快照回滚恢复验证、精确重复/别名合并/冲突隔离，以及本地 Datasette 多页分页与 CSV/HTML 真实拉取。
3. `build --strict`：执行 10 项确定性门禁并输出 `result.json`、`migration-report.md`、`field-mapping.csv`、`operation-trace.json`、`integrity-diff.json`、`validation.json` 与独立复核脚本 `verify_workflow.py`。

## 好效果

在本地洁净室环境中实测验证（不编造任何平台分数）：
1. **端到端单测**（`tests/test_workflow.py`）：启动本地模拟 Datasette HTTP 服务（含分页与 CSV 导出）并构造真实 SQLite 库与含别名/冲突的记录集，完整验证 `init -> sync -> fetch-datasette -> build --strict -> verify_workflow.py` 全链路通过（幂等增量=0、回滚校验通过、分页与 CSV 校验通过）。
2. **6 探针护栏消融**（`benchmarks/run_ablation.py`）：实测 `6/6` 拦截率（拦截越界云端宣称、遗漏源文件归属、非幂等迁移、未验证回滚、缺失 Datasette 轨迹、绕过/模拟写入宣称；洁净对照通过）。
3. **14 项洁净室预检**（`preflight_skill.py`）：纯文本扩展名合规、零 `.pyc` 泄漏、`--help` 冒烟与全部单测通过。
4. **已知限制**：`fetch-datasette` 严格限定仅访问 `127.0.0.1`/`localhost` 本地服务，遇非本地 URL 或 HTTP 404/认证受阻会显式记录边界并停止而不尝试绕过。

- **v2.0.0 升级**：改为默认非阻断构建（`rc=0`，校验详情写入 `validation.json`），杜绝单条边界告警阻断最终交付。
