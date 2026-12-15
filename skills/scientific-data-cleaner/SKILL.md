---
name: scientific-data-cleaner
description: >-
  面向含存储/编码故障、数据字典、分指标单位与质控规则及清洗工单的已发表科研汇总转录表，执行只读字节与字段级故障体检、外置声明式规则清洗（编码/全角/零宽字符/乱码/x10^科学计数法/无歧义ISO日期修复、真值 0 与缺失/哨兵码/未检出/低于检出限严格分离、可逆单元格及配对单位列换算、真实主键精确与近似去重、物理/质控越界仅打标不静默删改）、零漂移结果表反算质量报告与单元格级审计日志，交付可独立复核的 cleaned/*.csv、cleaning-rules.json、cleaning-audit-log.csv/.json、reproduce_clean.py 与 result.json。绝不覆盖 /input/，严禁对缺失/无效源值均值填补或推断总体统计量。
license: MIT
metadata:
  version: "1.1.0"
  compatibility: "Python 3.9+ stdlib only (zero external runtime dependencies)"
---

# 科研数据清洗、外置规则执行与零漂移质控引擎（Scientific Data Cleaner v1.1）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 精读字典/规则/工单并编写外置规则 → `build`）**，控制在 **6–12 步**内交付；stdout 仅输出精简摘要。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/clean_engine.py` 仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True`）。完整清洗与质控规范见 [references/domain-rules.md](./references/domain-rules.md)。

---

## 第一步：只读字节/编码故障体检、字段画像与 32 KB 全语境摘要（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`，再运行：

```bash
python3 "$SKILL_ROOT/scripts/clean_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

该命令自动完成：
1. **字节与字段级只读诊断**：登记 `/input/` 全部原始文件 SHA-256（确保后续不可变校验），检测 UTF-8/UTF-16 BOM、非 UTF-8 编码、零宽字符（`\u200b`）、乱码符号（`Âµ`、`mg/LÂ`、`â€“`）、全角数字/标点、`x10^` 科学计数法、分隔符异常、真值 `0` vs 哨兵码（`-999`/`NA`/`null`）vs `ND`/`<LOD`、混排单位后缀、精确与近似主键重复组。
2. **全量字典/工单语境与早期检查点**：优先完整注入数据字典、单位/QC 规则、清洗工单及每张表画像至 `/app/work/corpus-digest.md`（32 KB 甜点区），生成 `/app/work/profile-summary.md`、预填声明式 `/app/work/clean-spec.starter.json` 及**不覆盖式早期 `partial` 检查点** `/app/output/result.json`。

---

## 第二步：精读数据字典、单位/质控规则与清洗工单，编写声明式规则配置

精读 `/app/work/corpus-digest.md`、`/app/work/profile-summary.md` 与 `/input/` 原始数据字典/规则/工单，基于 `/app/work/clean-spec.starter.json`（模板见 [assets/clean-spec-template.json](./assets/clean-spec-template.json)）编写 `/app/work/clean-spec.json`（额外契约字段入 `contract_fields`）及完整工单说明 `/app/work/answer.md`。

### 七条科研数据清洗保真红线（直接决定 40 分效果与 25 分增益）

1. **绝不修改 `/input/` 原文件**：全部清洗产物仅写至 `/app/output/cleaned/`；`build` 自动复核 `/input/` SHA-256 零篡改。
2. **严禁均值/中位数/0 静默填补，严禁推断原始总体统计量**：输入为已发表汇总转录表（非原始实验观测），缺失、无效哨兵码（如 `-999`/`NA`）、`not_detected` 与 `below_LOD`（`<LOD`）必须置空数值格并在伴生 `*_status` 列打显式语义标签（`missing_entry` / `invalid_sentinel` / `not_detected` / `below_LOD`），**绝不填补均值/0 或冒充原始实验推断总体分布**。
3. **真值 `0` 与缺失/未检出严格分离**：真实测得/公布的 `0` / `0.0` 必须完整保留为数值 `0`；`ND`/`<LOD`/哨兵码绝不可压成 `0`。
4. **按数据字典声明精确单位换算、日期规范与有效位**：在 `column_rules[].unit_conversions` 显式写入源单位到 `target_unit` 的精确换算因子（若单位独立成列则配 `"unit_column"`，换算后自动同步目标单位，并兼容 `μ`/`µ` 与空格变体；ASCII `ug/L` 与 `µg/L` 均须在字典显式映射）；日期列设 `"role": "date"` 仅规范无歧义日期为 `YYYY-MM-DD`（歧义日期标 `AMBIGUOUS_DATE` 不盲猜）；未声明换算因子的异常单位保留原值并打 `*_qc_flag`。
5. **按真实主键去重并记录取舍依据**：在 `primary_key_columns` 与 `dedup_policy` 指定真实复合主键、`normalize_key: true` 与保留策略（`most_complete` / `first` / `last`），确保 `rows_raw - dedup_removed == rows_cleaned` 且每条删并均有单元格/行级审计记录。
6. **物理/质控越界异常仅打标保留，不静默删行**：对超出 `physical_min` / `physical_max` 或数值列混入非数字字符的条目写入 `*_qc_flag` 与 `cleaning-audit-log.csv/.json` 并保留原值，留给下游复核。
7. **报告数字 100% 由落盘清洗表反算，杜绝表文不一**：严禁手工臆填清洗后行数或缺失率，`build` 直接重读 `/app/output/cleaned/*.csv` 反算每张表、每列与每类故障统计。

---

## 第三步：一键执行外置规则、零漂移反算核对与复跑脚本交付（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/clean_engine.py" build \
  --spec /app/work/clean-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，问题写入 `warnings` 与 `validation.json`；严格模式加 `--strict`）。自动执行声明式规则生成清洗表、反算列级与故障分类统计、核验 10 重护栏（含当次 `output_contract.required_files` 产出防残留检查）、适配 `output_contract`、输出独立复核 CLI `reproduce_clean.py` 并清除 `.checkpoint_sha`。

- **完整交付物（`/app/output/`）**：`result.json`、`cleaned/*_cleaned.csv`、`data-quality-report.md`、`quality-summary.json`、`cleaning-rules.json`、`cleaning-audit-log.csv`（合同请求时按需镜像 `cleaned_table.csv` 与 `cleaning-audit-log.json`）、`reproduce_clean.py`、`validation.json`。**最终回复中直接给出清洗前后行数与去重核对表、编码/零宽/单位/日期/哨兵码/未检出/越界异常处置摘要、字段级质量统计表、无填补/非原始实验边界声明及 `/app/output/` 文件清单。**
