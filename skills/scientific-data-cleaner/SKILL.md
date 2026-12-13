---
name: scientific-data-cleaner
description: Read-only byte/encoding diagnostics and declarative rule-driven cleaning engine for published scientific tables. Separates true zero from missing/sentinel/ND/<LOD values without silent imputation, enforces exact case-sensitive and affine unit conversions (including long-format per_metric_rules), primary-key deduplication with conflict retention, date format validation, physical-bound flagging, zero-drift post-write metrics, cell-level audit logs, and reproduce_clean.py delivery.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib only (zero external runtime dependencies)"
---

# 科研数据清洗与零漂移质控引擎（Scientific Data Cleaner v2.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` 只读体检 → 精读字典/工单写外置规则 → `build` 清洗、反算与审计）**；详尽 `column_rules` / `per_metric_rules` / 日期与哨兵码配置示例见 [references/domain-rules.md](./references/domain-rules.md)。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

## 第 1 步：只读字节/编码故障体检与 32 KB 语境摘要（`init`）

```bash
python3 "$SKILL_ROOT/scripts/clean_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/clean-spec.starter.json /app/work/clean-spec.json
```

自动登记 `/input/` SHA-256（不可变保护）、检测 BOM/非 UTF-8 编码/乱码/全角/分隔符异常、真值 `0` vs 哨兵码（`-999`/`NA`）vs `ND`/`<LOD`、混排单位与主键重复组，输出 `/app/work/corpus-digest.md`、`profile-summary.md`、预填规格与早期 `partial` 检查点。

## 第 2 步：按数据字典与工单编写外置清洗规则（`clean-spec.json`）
精读 `/app/work/corpus-digest.md` 及 `/input/` 原始数据字典与工单，严守 7 条数据保真铁律：
1. **绝不修改 `/input/` 原文件**：所有产物写入 `/app/output/cleaned/`，`build` 自动复核输入 SHA-256 零篡改。
2. **严禁均值/中位数/0 静默填补，严禁冒充原始实验推断总体统计量**：缺失、哨兵码、`ND`、`<LOD` 必须置空数值格并在伴生 `*_status` 列打显式语义标签（`missing_entry`/`invalid_sentinel`/`not_detected`/`below_LOD`）。
3. **真值 `0` 与缺失/未检出严格分离**：真实测得 `0` 保持数值 `0` 并参与物理边界检查；编号列设 `role: "identifier"` 保留 `000`/`9999`，仅在字典确认后才按列设 `use_default_sentinels: false` 并明示自定义 `sentinel_values`。
4. **精确单位换算（区分大小写与偏移）**：在 `unit_conversions` 或长表 `per_metric_rules` 用十进制字符串声明因子（如 `mW: "0.001"`、`MW: "1000000"`、`°C: {"factor": "1", "offset": "273.15"}`，`μ`≡`µ`）；未知量纲保留原值打 `*_qc_flag`，先换算再判物理上下界。
5. **真实主键去重与冲突保留**：确认观测单位后再开 `dedup_policy`（默认 `normalize_key: false`, `keep: "review"`）；缺任一键分量标 `incomplete_key` 保留，同键内容冲突标 `key_conflict` 保留；归一主键保留希腊字母、重音与符号，确保 `rows_raw - dedup_removed == rows_cleaned`。
6. **日期与物理越界保真**：按字典显式指定 `date_formats`（严禁猜测月日顺序，非法闰日/歧义日期保原文标 QC）；越界或非数字条目仅打标保留，不静默删行。
7. **报告数字 100% 由落盘清洗表反算**：严禁手抄行数或缺失率，`build` 重读 `/app/output/cleaned/*.csv` 零漂移反算。

## 第 3 步：一键执行清洗、零漂移反算与复跑交付（`build`）

```bash
python3 "$SKILL_ROOT/scripts/clean_engine.py" build \
  --spec /app/work/clean-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（退出码 `0`，告警写入 `validation.json`；严格模式加 `--strict`）。抽查清洗前后行数、每种单位反算、`unit-mapping-table.csv` 与 `cleaning-audit-log.csv`，确认交付 `/app/output/result.json`、`cleaned/*_cleaned.csv`、`data-quality-report.md`、`cleaning-rules.json` 与 `reproduce_clean.py` 后简洁汇报核对结果与边界。
