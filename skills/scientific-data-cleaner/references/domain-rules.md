# 科研数据清洗与质控领域规范（Domain Rules — v1.1.0）

## 1. 四类缺失语义与真值 `0` 严格分离表

| 源值形态 | 清洗后数值格 | 伴生 `*_status` 标签 | 严禁动作 |
|---|---|---|---|
| 真实 `0` / `0.0` / `０．００` | `0`（原样保留） | （空） | 严禁误标缺失（若搭配未映射单位列仍须打标 `UNMAPPED_UNIT`） |
| 空白 / 纯空格 | `""`（空） | `missing_entry` | 严禁填 0 / 均值 / 中位数 |
| `-999` / `-999.0` / `NA` / `null` / `#N/A` 等哨兵码 | `""`（空） | `invalid_sentinel` | 严禁保留 `-999` 参与下游计算或填补 |
| `ND` / `n.d.` / `Not Detected` / `未检出` | `""`（空） | `not_detected` | 严禁强制写成 `0` |
| `<LOD` / `<LOQ` / `BLQ` / `BDL` / `BQL` / `<0.05` / `低于检出限` | `""`（空） | `below_LOD` | 严禁截断成 `0` 或随意取 `LOD/2`（除非工单显式要求） |

## 2. 编码、隐藏字符、科学计数法、日期与可逆单位换算

- **字节与字符层修复**：检测 UTF-8/UTF-16 BOM、非 UTF-8 编码、CRLF 行尾、零宽字符（`\u200b`/`\u200c`/`\u200d`/`\u2060`/`\ufeff`）、全角数字/标点（`０-９`、`．`、`－`）、`x10^` / `×10^` 科学计数法及典型乱码符号（`Âµ`→`µ`、尾随孤立 `Â` 如 `mg/LÂ`→`mg/L`、`â€“`→`-`），在输出副本 `/app/output/cleaned/` 中统一写为 UTF-8 LF 无 BOM，同时保留 `/input/` 原文件只读不变。
- **单位换算（内联与配对列）**：所有换算因子必须在 `column_rules[].unit_conversions` 显式外置（支持单元格内联单位如 `500 ug/L` 及配对单位列 `unit_column: "Unit_Raw"`；自动等价归一化 `μ`/`µ` 及空格但不混淆 `µ` 与 ASCII `u`）。配对单位列换算后默认同步更新为 `target_unit`（除非声明 `preserve_raw_unit_column: true`），避免数值与单位列自相矛盾；未定义单位一律原样保留并打标 `*_qc_flag = UNMAPPED_UNIT:...`。
- **日期标准化（`role: "date"`）**：仅将无歧义日期（如 `YYYY/MM/DD`、`YYYY.M.D`、`15-Mar-2025`）转为 ISO-8601 `YYYY-MM-DD`；对 `MM/DD/YYYY` 与 `DD/MM/YYYY` 均有歧义的日期（如 `03/04/2025`）原样保留并标记 `AMBIGUOUS_DATE`，严禁猜测。

## 3. 主键去重与物理/质控异常处置

- **主键去重**：使用数据字典定义的真实主键（支持复合键），规范化大小写、空格与连字符识别近似重复；默认保留信息完整度最高的一条（`keep: "most_complete"`），在 `cleaning-audit-log.csv` 与 `cleaning-audit-log.json` 记录被合并行号、主键、完整度对比及 `rule_id`，强制满足 `rows_raw - dedup_removed == rows_cleaned`。
- **异常值仅打标不静默删改**：超出 `[physical_min, physical_max]` 或数值列混入非数字文本时，在 `*_qc_flag` 打标并记录审计日志，保留原始数值供课题组复核。

## 4. 零漂移报告核对与边界守卫

- 所有表级、列级与故障分类统计（清洗前后行数、去重条数、有效数值数、真值 `0` 数、缺失/哨兵/`ND`/`<LOD` 数、越界打标数、缺失率）均由 `build` 在清洗 CSV 落盘后重新解析计算，确保 `data-quality-report.md`、`quality-summary.json`、`cleaning-audit-log.csv/.json` 与结果表（含合同请求的 `cleaned_table.csv` 镜像）100% 对齐，并可由 `/app/output/reproduce_clean.py` 独立复验。
- 明确遵循汇总转录表边界：不宣称原始实验数据，不推断总体分布参数，不虚构 `quality-gold.md`。
