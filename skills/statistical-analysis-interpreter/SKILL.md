---
name: statistical-analysis-interpreter
description: >-
  对 CSV、TSV、JSON 和 SQLite 进行描述统计、组间或配对比较、相关、列联分析与回归。按独立样本核对分母，报告效应量、区间、多重比较和敏感性结果。
license: MIT
metadata:
  version: "3.4.2"
  compatibility: "Python 3.9+ standard library with sqlite3. Optional NumPy and SciPy"
---

# 科研统计分析与结果解读

先把工单写成可回答的统计问题。明确观测单位、主要结局、对照方向、研究设计和可解释范围，随后把每个判断连回分析编号和原始数据。

## 一、核对工单与材料

在同一个终端会话执行下列命令。若任务文件、输入或技能目录另有指定，请先调整变量。输入和程序目录保持只读，每项任务使用独立的工作目录和输出目录。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
INPUT="${INPUT:-/input}"
CASE="${CASE:-$INPUT/case.json}"
WORK="${WORK:-/app/work}"
OUT="${OUT:-/app/output}"
ENGINE="$SKILL_DIR/scripts/stats_engine.py"
SPEC="$WORK/stats-spec.starter.json"
python3 -B "$ENGINE" init --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT"
```

先读任务文件，列出 `case_id`、交付文件、必填字段与允许的状态。再读 `corpus-digest.md` 和 `data-profile.json`。用 `inputs-inventory.csv` 核对 CSV 与 SQLite 的来源、表名和行数，检查重复、缺失、常量列及其单位。
检查点保存当前进度。打开 `$SPEC`，把自动建议改成与工单和原文一致的方案。

## 二、填写本次规格

1. 在 `study_design` 说明研究设计，在 `cleaning_rules` 交代缺失、重复和异常值处理。按字段配置 `missing_tokens_by_column`。同一份数据的 CSV 与数据库副本先核对，再选一个来源分析。初筛按列名对齐，保留前导零和重复行，区分空串与数据库空值。遇到列名歧义或类型差异，先按字典确认再作判断。
2. 每项 `analyses` 给出唯一 `analysis_id`、`source_rel`、`analysis_type` 和变量名。SQLite 补 `table_name`。`reported_n` 对应源表行数，实际分析分母由程序重算。`units` 记录现有单位。
3. 独立试件可填 `unit_id` 检查重复。宽表前后测用 `paired_t` 的 `x_col` 和 `y_col`，长表补 `pair_id`、`condition_col`、`before_level`、`after_level`。先核对一名对象在每个阶段有几条记录。
4. 按问题事先选 `primary_test` 和 `family_id`。比较均值、秩次或线性关系时，用相应效应和区间表达结果。有可解释的实际差异门槛时填写 `practical_threshold` 并注明依据。
5. 每条 `interpretations` 绑定 `analysis_id`，填 `claim_id`，可用 `conclusion` 的 `{computed_summary}` 引用计算结果。补上可比性、潜在混杂和外推范围，避免把观察性关联写成干预效果。

可参照[可执行示例](assets/stats-spec-template.json)的字段组合。[参数和判读规则](references/domain-rules.md)说明如何处理特殊输入。
示例中的文件名、读数和结论只对应随包合成材料。

## 三、生成并复核

```bash
python3 -B "$ENGINE" build --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT" \
  --spec "$SPEC" --index "$WORK/material-index.json"
```

估计无法计算时先查分母和研究设计。若存在常量、样本不足或配对歧义，保留可报告的描述量与原因，再判断能回答哪一部分。

- 对照 `sample-accounting.csv` 逐项核对源行数、剔除行、缺失字段、无效数字和独立分析单元。配对结果还要核对完整配对数与差值方向。
- 阅读 `statistical-report.md` 和 `statistical-results.csv`。先看效应及区间，再看原始与校正后概率。用 `statistical-assumptions-and-sensitivity.csv` 复核去除异常值前后方法、样本量和方向。
- 从 `data-provenance-audit.json` 找到来源。独立脚本检查交付文件，重算脚本按保存的计划重新计算各项分析。

先看 `validation.json` 和 `run-manifest.json`。核对实际文件、当前输入和本次构建记录。工单要求复现或关键结果有疑点时，按[复核说明](references/domain-rules.md)单独重算。

```bash
python3 -B "$OUT/verify_delivery.py" --input-dir "$INPUT" --with-domain --report "$WORK/delivery-review.json"
```

## 四、交付与修正

- 对照 `result.json` 和 `delivery-review.json`。只有必交件齐全且 `complete` 为真时才报告完成。
- 声明 `compare_snapshot` 时逐值核对重复次数。样本不一致时把相关结论标为待核。
- 只对能定位的问题修正一轮，输入改变后重新 `init`。仍有缺口时交付已核实部分，列明限制和文件位置。
