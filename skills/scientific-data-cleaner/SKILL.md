---
name: scientific-data-cleaner
description: >-
  把带有乱码、混合单位、缺失码和疑似重复的科研转录表整理成可追溯的分析表。逐条保留原始行去向，复核真实零值、检出限和单位。
license: MIT
metadata:
  version: "3.4.2"
  compatibility: "Python 3.9+ standard library"
---

# 科研转录表清洗与质控

先读工单、数据字典和质控说明，标出表格来自汇总转录还是逐次测量。交付清洗表的同时，让接手人能从任一异常单元格找到原值、规则和保留记录。

## 一、核对工单与材料

在同一个终端会话执行下列命令。若任务文件、输入或技能目录另有指定，请先调整变量。输入和程序目录保持只读，每项任务使用独立的工作目录和输出目录。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
INPUT="${INPUT:-/input}"
CASE="${CASE:-$INPUT/case.json}"
WORK="${WORK:-/app/work}"
OUT="${OUT:-/app/output}"
ENGINE="$SKILL_DIR/scripts/clean_engine.py"
SPEC="$WORK/clean-spec.starter.json"
python3 -B "$ENGINE" init --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT"
```

先读任务文件，列出 `case_id`、交付文件、必填字段与允许的状态。再读 `profile-summary.md` 和 `corpus-digest.md`。从 `material-index.json` 核对各表的相对路径、原始行数、编码异常和不可读文件。
检查点保存当前进度。打开 `$SPEC`，把自动建议改成与工单和原文一致的方案。

## 二、填写本次规格

1. 每张待处理表对应一项 `table_rules`。用 `table_rel` 指向原表，`output_name` 填独立 CSV 文件名。字段改名写入 `column_rename_map`，列规则优先使用源列名。原始编号、批次和样本名按文本处理，保留前导零。
2. 按列确定 `role`。测量值用 `numeric_metric`，日期用 `date`。把字典确认的无效码填入 `sentinel_values`，逐一复核 `review_sentinel_candidates`。测量零、空格、未检出和低于检出限需要分别计数。1.2×10⁻³ 按科学计数读入，m² 保留为单位。缺少指数符号的歧义写法留待复核。
3. 单位写在另一列时给出 `unit_column`。按字典填 `target_unit` 和 `unit_conversions`，用目标单位设定 `physical_min`、`physical_max`。若行内单位与单位列冲突，查看保留的原文和标记，再决定如何修正来源。
4. 确认 `primary_key_columns` 能唯一识别观测后再启用 `dedup_policy.enabled`。有重复测量时把访视或批次纳入组合键。近似匹配、保留首条或保留最完整记录都需要工单依据。
5. 将表格范围、依据和未决事项分别写入 `scope_boundary`、各规则的 `rationale` 与 `uncertainties`。汇总值只能按汇总表口径解释。

可参照[可执行示例](assets/clean-spec-template.json)的字段组合。[参数和判读规则](references/domain-rules.md)说明如何处理特殊输入。
示例中的文件名、读数和结论只对应随包合成材料。

## 三、生成并复核

```bash
python3 -B "$ENGINE" build --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT" \
  --spec "$SPEC" --index "$WORK/material-index.json"
```

按任务要求保留原始有效数字。需要固定结果文件名时核对清洗表及副本，尤其注意多张表的文件名是否会相互覆盖。

- 从 `cleaned/` 抽查保留的零、无效码、检出限、换算值和越界值。用 `record-map.csv` 对照原记录、代表记录与结果行号。
- 按表核对原始行数减去合并条数等于结果行数。再对照 `quality-summary.json`、`data-quality-report.md` 和 `cleaning-audit-log.csv`，区分已修复、保留待查和无法读取。
- 审查 `cleaning-rules.json` 中的单位与去重规则。重建脚本从原表再算一次清洗结果，输出应与交付副本一致。

先看 `validation.json` 和 `run-manifest.json`。核对实际文件、当前输入和本次构建记录。工单要求复现或关键结果有疑点时，按[复核说明](references/domain-rules.md)单独重算。

```bash
python3 -B "$OUT/verify_delivery.py" --input-dir "$INPUT" --report "$WORK/delivery-review.json"
```

## 四、交付与修正

- 对照 `result.json` 和 `delivery-review.json`。只有必交件齐全且 `complete` 为真时才报告完成。
- 核对遗漏表格与重复主键的去留记录。未检出、低于检出限与真实零值分别处理。
- 只对能定位的问题修正一轮，输入改变后重新 `init`。仍有缺口时交付已核实部分，列明限制和文件位置。
