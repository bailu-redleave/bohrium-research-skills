# 参赛提交说明 — 科研资料入库、版本管理与归档（Research Archive Governor v1.0）

## 1. 好任务

科研课题结题与跨团队交接中，资料库管理最容易断链：AI 往往只给一纸分类建议而不动手落库、或直接移动覆盖重名文件导致版本链断裂、按文件名而非内容哈希去重、静默跳过空文件/损坏件却报告“全部完成”、或凭文件名臆猜元数据字段。本作品提供真正落盘且非破坏的六维治理与归档流水线，让整批科研资料半年后仍可复跑、可验证、可安全回滚。

## 2. 好作品

- **两步确定性流水线（`init` → `build`）**：纯 Python 3.9+ 标准库实现（`scripts/archive_engine.py` + `scripts/core_guardrails.py`），无强制外部依赖。
- **核心能力与八重护栏**：
  1. 六维只读预审（文件类型、元数据与出处、目录层级、八进制权限、SHA-256 重复簇、版本/别名家族）并冻结 `/input/` SHA-256；
  2. 真实落盘 `/app/output/archive/`，逐文件校验 `source_sha256 == archived_sha256` 且拦截路径穿越与重名覆盖碰撞；
  3. 强制基于 SHA-256 内容哈希去重（同哈希重复簇仅保留 1 份主本，其余记 `dedup_pointer_only`）；
  4. 无环版本替代链校验（`supersedes` 闭环检测 + 必填 `version_diff_summary`），完整保留历史旧版；
  5. 损坏/空文件诚实隔离（`quarantine` + `exceptions[]`），交付 `archive-manifest.json`、`operations-log.json` 及两个独立复核 CLI（`verify_archive.py` 与 `rollback_archive.py`）。

## 3. 好效果

在本地合成对照消融基准（`benchmarks/run_ablation.py`，与平台隐藏正式案例无关）中，6 组高频对抗故障（漏登记输入文件、同 SHA-256 副本重复归档、目标归档路径重名覆盖碰撞、版本链环路/缺差异说明、损坏文件误作主本归档、静默跳过异常文件）实现 6/6 精准拦截；在 `examples/minimal-demo/` 上通过 `--strict` 零告警且 `verify_archive.py` 与 `rollback_archive.py` 均验证 `rc=0`。实际测评结果以官方 DeepSeek Harness 成绩为准。
