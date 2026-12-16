---
name: multistep-scientific-data-analysis
description: >-
  把科研表格的清洗、联表、派生变量、统计、图表和报告串成可复查的流程。逐行跟踪数据去向，逐项记录分析分母，按指标名称把结果填入报告。
license: MIT
metadata:
  version: "3.4.2"
  compatibility: "Python 3.9+ standard library with sqlite3. Optional SciPy, NumPy and Matplotlib"
---

# 多步骤科研数据分析

先读数据字典和交付清单，明确主表的一行代表什么、哪些表需要连接、哪些问题独立作答。按清洗、分析、回填的顺序安排依赖，保留每一步的依据。

## 一、核对工单与材料

在同一个终端会话执行下列命令。若任务文件、输入或技能目录另有指定，请先调整变量。输入和程序目录保持只读，每项任务使用独立的工作目录和输出目录。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
INPUT="${INPUT:-/input}"
CASE="${CASE:-$INPUT/case.json}"
WORK="${WORK:-/app/work}"
OUT="${OUT:-/app/output}"
ENGINE="$SKILL_DIR/scripts/pipeline_engine.py"
SPEC="$WORK/pipeline-spec.starter.json"
python3 -B "$ENGINE" init --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT"
```

先读任务文件，列出 `case_id`、交付文件、必填字段与允许的状态。再读 `case-brief.md`、`data-inventory.json` 和 `data-dictionary.starter.csv`。确认主表、辅助表、同源副本、联表键和缺失码。
检查点保存当前进度。打开 `$SPEC`，把自动建议改成与工单和原文一致的方案。

## 二、填写本次规格

1. 在 `primary_source` 写相对文件名。SQLite 另给表名或只读查询。把独立的辅助表分析放在对应条目的 `source_file`，同一数据的不同导出副本先核对行数与共享字段。工单要求完整对账时，在返回明细的只读查询中加 `"compare_rows":{"text":["id","grp"],"numeric":["y"]}`，列名改为实际同名字段。对照清洗前的完整主表，保留前导零和重复次数。汇总查询仍用 `compare_metrics`。
2. 逐项填写 `cleaning_steps`。先对照字典标记缺失、改名、统一单位，再做去重、联表和派生。每步说明依据，区分独立重复测量与重复录入。IQR 规则优先做标记。
3. 对 `left_join` 明确 `on`、`columns` 和 `validate`。逐列确认键、基数及允许的失配。右表同键多行时先解决粒度，再做多对一联表。
4. 每项 `analyses` 指定 `id`、`type`、字段和检验方向。按假设族设置 `family_id`。指定 `exclude_flagged_outliers` 时检查 `flag_col`，若筛选后没有样本，保留该分析不可估计的原因。
5. 在 `report-template.starter.md` 编排结论，指标用 `{{分析编号.字段.指标}}`。示例 `{{D.response.mean:.2f}}` 需要名为 D 的描述统计和 response 字段。按实际任务替换自动建议，检查每个占位符。

可参照[可执行示例](assets/pipeline-template.json)的字段组合。[参数和判读规则](references/stats-and-cleaning-rules.md)说明如何处理特殊输入。另见[查询核对与按需复现](references/domain-rules.md)。
示例中的文件名、读数和结论只对应随包合成材料。

## 三、生成并复核

```bash
python3 -B "$ENGINE" run --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT" \
  --spec "$SPEC" --report-template "$WORK/report-template.starter.md"
```

核对 `validation.json` 的 `valid`。缺筛选列、重复联表键或错列时，暂停受影响的分析并说明原因。

- 先看 `stage-checkpoints.json`，用 `row-lineage.csv`、`cleaning-ledger.csv` 和 `join-audit.json` 核对删行、重键、未匹配和未使用的右表记录。
- 逐项比较 `analysis-samples.csv`、`descriptive-summary.csv`、`stats-summary.csv` 和 `sensitivity-summary.csv`。查看 `data-dictionary.csv` 中派生字段及联表字段的单位。
- 从 `analysis-report.md` 抽取一个数，在 `report-bindings.csv` 找到键、精度和来源值，再查 `metrics-registry.json`。复跑脚本会逐份比较分析产物。

先看 `validation.json` 和 `run-manifest.json`。核对实际文件、当前输入和本次构建记录。工单要求复现或关键结果有疑点时，按[复核说明](references/domain-rules.md)单独重算。

```bash
python3 -B "$OUT/verify_delivery.py" --input-dir "$INPUT" --report "$WORK/delivery-review.json"
```

## 四、交付与修正

- 对照 `result.json` 和 `delivery-review.json`。只有必交件齐全且 `complete` 为真时才报告完成。
- 联表或过滤失败时，明确哪些分析无法回答。只引用能追溯到有效样本与指标的数字。
- 只对能定位的问题修正一轮，输入改变后重新 `init`。仍有缺口时交付已核实部分，列明限制和文件位置。
