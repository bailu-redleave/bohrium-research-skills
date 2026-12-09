---
name: literature-library-curator
description: >-
  面向真实多文件科研资料库执行可复核、幂等、可回滚的文献分类、受控标签生成、规范自动命名、哈希+DOI+标题去重、版本关系维护与批量整理：真实物化目录树至 /app/output/library/（不修改只读 /input/），对重复下载/预印本/别名副本做非破坏性归档（_archive/），对损坏/加密/无文本层扫描件诚实隔离（_quarantine/），禁止凭空补造作者/年份/DOI，并生成可运行回滚脚本 rollback.py 与全量 SHA-256 操作日志。不适用于单篇精读翻译、论文润色或在线文献检索发现。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core; optional silent PyMuPDF/python-docx with safe fallback"
---

# 文献分类、命名、去重与可回滚整理引擎（Literature Library Curator v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 核对元数据与整理方案 → `build` 真实落盘与校验）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/curator_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`），不修改 `/input/`，全部整理产物幂等物化至 `/app/output/library/` 并附带可独立验证的 `rollback.py`。完整规则见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：全量盘点真实文件、哈希、元数据与重复/版本簇（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/curator_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **真实文件盘点与异常检测**：递归扫描 `/input/` 全部真实文件（跳过 `case.json`/`task.md`），计算 SHA-256、字节大小与可读性（自动识别 0 字节损坏文件、假 PDF 头、加密 PDF、无文本层扫描件、破损 JSON），仅抽取文件内容中**实际可观测的元数据**（缺失项留空或标 `UNKNOWN`，绝不编造）。
2. **三层重复聚类与全量文本摘要**：自动聚类 SHA-256 完全重复簇、同 DOI 与近标题版本/别名簇，输出 `/app/work/library-inventory.json`、完整任务契约与全量文档正文的 `/app/work/corpus-digest.md`、`/app/work/case-brief.md`、覆盖 **100% 真实输入文件** 的草稿方案及早期 `partial` 检查点 `/app/output/result.json`。

---

## 第二步：核对原文元数据并编写整理方案

精读 `/app/work/corpus-digest.md`、`/app/work/case-brief.md` 与 `/input/` 真实文件（含行政版本说明、别名映射、元数据与工单检索问题，严禁凭文件名猜测或编造外部 Zotero/出版商记录），基于 `/app/work/curator-plan.starter.json`（样例见 [assets/curator-plan-template.json](./assets/curator-plan-template.json)）编写 `/app/work/curator-plan.json`（额外契约字段入 `contract_fields`）及直答工单检索与恢复问题的 `/app/work/answer.md`。

### 六条文献整理保真红线（直接决定 40 分实际效果与 25 分增益）

1. **真实物化目录而非口头建议**：`build` 会将每份输入文件真实复制重命名至 `/app/output/library/<category_path>/<standardized_filename>` 并做逐字节 SHA-256 校验，确保交付物可直接入库。
2. **100% 文件覆盖与零破坏性删除**：输入批次每一份文件均须出现在 `items[]`；重复下载（`archive_duplicate`）、被正式版替代的预印本（`archive_superseded`）与别名副本（`archive_alias`）**一律非破坏性归档至 `_archive/`**，严禁静默覆盖或删除。
3. **严禁伪造元数据，缺失字段显式降级**：原文未提供的作者、年份、期刊或 DOI 必须记入 `missing_fields[]` 并在文件名按降级规则用 `UnknownAuthor` / `NoYear`，严禁编造占位 DOI 或作者。
4. **区分完全重复、预印本/正式版、修订版、补充材料与行政记录**：在 `version_relationships[]` 显式写明 `relation_type`（`exact_duplicate` / `preprint_to_published` / `revised_version` / `alias_copy` / `supplementary_of` / `admin_note_for`）、主副本路径、依据与保留策略。
5. **受控标签防爆炸**：在 `tag_taxonomy.controlled_tags` 定义规范词表与同义合并映射（`synonym_merges`），每篇标签均来自受控词表。
6. **异常文件诚实隔离与可回滚**：损坏、加密或无文本层扫描件使用 `action: "quarantine_unreadable"` 归入 `_quarantine/` 并记入 `exceptions[]` 与 `uncertainties`，绝不把未完成写成完成。

---

## 第三步：一键物化目录树、生成回滚脚本并执行 10 项审计（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/curator_engine.py" build \
  --spec /app/work/curator-plan.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/library-inventory.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动完成 10 项审计（100% 覆盖、SHA-256 校验、零覆盖碰撞、文件名合规、禁造假元数据、受控标签、去重/版本链一致、异常隔离诚实性、可运行 `rollback.py`、严格 `output_contract` 并清除 `.checkpoint_sha`）。

- **完整交付物（`/app/output/`）**：`library/`（真实整理后目录与文件）、`library-index.json`（可检索多维索引与别名映射）、`directory-tree.txt`、`result.json`、`curation-report.md`、`library-manifest.csv`、`version-relationships.csv`、`tag-taxonomy.json`、`operations-log.json`、`rollback.py`、`validation.json`。**最终回复中直接给出整理目录树、重命名与去重/版本关系对照、工单检索问答、隔离异常与 `rollback.py` 回滚说明。**

---

## 异常处理原则

- **损坏 / 加密 / 无文本层扫描件 / 破损 JSON**：归入 `library/_quarantine/` 并在 `exceptions[]` 写明恢复动作（OCR 或补齐原文件），按实际完成度诚实标 `partial` 或 `answered`（带 `uncertainties`）。
- **同名冲突**：引擎自动追加 `_<sha6>` 后缀防覆盖并在 `warnings` 与 `operations-log.json` 留痕；重跑 `build` 保证完全幂等。
