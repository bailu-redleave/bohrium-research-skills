---
name: research-materials-librarian
description: "Non-destructive research file library management, alias deduplication, administrative version-chain governance, metadata provenance tracking, and recovery/index engine for real 9-document libraries — emitting real archived trees under /app/output/archive/, SHA-256 verification and rollback scripts without modifying /input/ or inventing original PDFs or private Zotero accounts."
---

# Research Materials Management Librarian (`research-materials-librarian` v1.0.0)

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读全量语境与版本说明编写入库方案 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/archive_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整归档与版本治理规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：六维文件体检、内容哈希去重探测与 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/archive_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **六维只读文件审计**：扫描 `/input/` 全部真实文件，采集文件类型、目录层级、八进制权限、字节大小、SHA-256 内容哈希、完全相同哈希重复簇、近标题版本/别名家族与损坏/空文件异常。
2. **全量语境与预填方案**：优先将 `/input/case.json` 契约与行政版本说明/别名清单/元数据表注入 `/app/work/corpus-digest.md`（32 KB 甜点区），生成 `/app/work/ingest-audit.md`、100% 覆盖 `/app/work/archive-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：核对版本说明、确定目录树、元数据出处与去重/版本链

精读 `/app/work/corpus-digest.md`、`/app/work/ingest-audit.md` 与 `/input/` 真实文档，基于 `/app/work/archive-spec.starter.json`（模板见 [assets/archive-spec-template.json](./assets/archive-spec-template.json)）编写 `/app/work/archive-spec.json`（额外契约字段入 `contract_fields`）及完整归档说明 `/app/work/answer.md`。

### 七条资料入库与版本归档保真红线（直接决定 40 分效果与 25 分增益）

1. **真正动手落盘归档树，且绝不修改 `/input/`**：`build` 按 `archive_plan[]` 将文件实际复制落库至 `/app/output/archive/`，逐文件校验 `source_sha256 == archived_sha256`，同时验证 `/input/` SHA-256 零变动。
2. **100% 文件入账，绝不静默跳过**：每个输入文件必归入 4 类动作之一：`archive_canonical`（主本归档）、`archive_superseded_version`（历史旧版保留）、`dedup_pointer_only`（同内容哈希重复指针）或 `quarantine`（损坏/空文件隔离）；所有异常须记入 `exceptions[]`。
3. **按内容 SHA-256 去重，不靠文件名盲猜**：同一 SHA-256 重复簇仅允许 1 个主本标 `archive_canonical`，其余副本标 `dedup_pointer_only` 并写 `duplicate_of`，杜绝重复入库与同名覆盖。
4. **保留无环版本链与差异说明**：旧版本通过 `archive_superseded_version` 保留不丢失，新版写明 `supersedes` 与 `version_diff_summary`（依据正文或行政版本说明，绝不覆盖旧版导致断链）。
5. **元数据必标真实出处 `field_provenance`**：仅限 `content` / `admin_note` / `companion_table` / `filename_only` / `missing_unverified`；缺项留空并诚实标注，绝不靠猜补齐项目号、作者或年份。
6. **长期归档含保存期限与权限范围**：在 `metadata` 写清 `retention_tier`、`access_scope` 与原始八进制权限，交付完整 `archive-manifest.json` 与 `operations-log.json`。
7. **附带独立校验与可回滚脚本**：自动生成 `/app/output/verify_archive.py`（全量 SHA-256 复核）与 `/app/output/rollback_archive.py`（安全回滚）。

---

## 第三步：一键真落库、八重审计与校验/回滚脚本交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/archive_engine.py" build \
  --spec /app/work/archive-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动真落盘 `/app/output/archive/`、执行 8 重护栏、生成 `verify_archive.py` 与 `rollback_archive.py` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`archive/`（真实落库目录树）、`archive-report.md`、`file-version-inventory.csv`（六维台账）、`archive-manifest.json`、`operations-log.json`、`verify_archive.py`、`rollback_archive.py`、`validation.json`。**最终回复中直接给出归档统计与落库目录树映射表、内容哈希去重与版本替代链、六维元数据与出处说明、损坏/异常隔离清单及 `/app/output/` 文件清单。**

> **Organizer Scope Guard (challenge-00e37955)**: Real local files only: never modify `/input/` or invent original PDFs, private Zotero accounts, or unprovided publisher revisions.
