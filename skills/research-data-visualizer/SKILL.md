---
name: research-data-visualizer
description: >-
  从 CSV、TSV、JSON 或 SQLite 绘制科研图。按研究设计选择趋势、配对、分布和相关图，保留有效样本数、单位、误差定义、图注和可重画的绘图数据。
license: MIT
metadata:
  version: "3.4.3"
  compatibility: "Python 3.9+ with Matplotlib and Pillow for full rendering. Optional SciPy"
---

# 科研数据可视化与图注

先明确每幅图要回答的问题和读者需要比较的对象。区分独立样本、同一对象的重复测量、同日重复和已汇总的统计量，再选择坐标、分组和不确定性表达。

## 一、核对工单与材料

在同一个终端会话执行下列命令。若任务文件、输入或技能目录另有指定，请先调整变量。输入和程序目录保持只读，每项任务使用独立的工作目录和输出目录。

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
INPUT="${INPUT:-/input}"
CASE="${CASE:-$INPUT/case.json}"
WORK="${WORK:-/app/work}"
OUT="${OUT:-/app/output}"
ENGINE="$SKILL_DIR/scripts/viz_engine.py"
SPEC="$WORK/viz-spec.starter.json"
python3 -B "$ENGINE" init --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT"
```

先读任务文件，列出 `case_id`、交付文件、必填字段与允许的状态。再读 `data-profile.json` 和 `corpus-digest.md`。核对源文件、表名、实际行数、变量含义、计量单位和缺失码，检查时间和编号有没有被当成一般数值。
检查点保存当前进度。打开 `$SPEC`，把自动建议改成与工单和原文一致的方案。

## 二、填写本次规格

1. 每幅图在 `charts` 中占一项。填写唯一 `chart_id`、`source_rel`、`chart_type`、`title`、轴字段与轴标签，SQLite 补 `table_name`。`reported_n` 写源行数。`figure_caption` 说明观测单位、组别和误差定义。
2. 看关联用 `scatter`，看分布用 `box`、`violin` 或 `histogram`，看趋势用 `line`。同一对象前后测选 `paired`，填 `pair_id` 和前后顺序。双因子分布用横轴与 `group_col` 共同分组。
3. 日历时间用完整 ISO 日期。组间共用采样日程时设 `shared_x`，缺测处留断点。同组同日多次观测先确认独立性，再填 `replicates`。均值可配 `ci95`、`sd` 或 `se`，中位数配 `iqr`。
4. 小样本优先叠加 `show_points`。双因子柱形图按组核查缺口，区分没有记录和已有记录但无有效值。组合不超过 36 个时在空位标记 NA，真实零值仍计入样本量。超过 36 个组合时不逐格标字。请按图注查 `figure_data_summary.csv` 中的 `detail_kind=empty_cell`，逐一核对缺口原因。柱形图保留零基线，相关矩阵用 `columns` 列出测量变量。只做描述时设 `group_inference` 为 `false`，另有推断问题时再展示检验和校正结果。
5. 让分组在黑白打印时也能通过符号或线型辨认。标题尽量短，轴标签带单位，图注交代样本量和缺测处理。把图型取舍写入 `selection_rationale`。

可参照[可执行示例](assets/viz-spec-template.json)的字段组合。[参数和判读规则](references/domain-rules.md)说明如何处理特殊输入。
示例中的文件名、读数和结论只对应随包合成材料。

## 三、生成并复核

```bash
python3 -B "$ENGINE" build --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT" \
  --spec "$SPEC" --index "$WORK/material-index.json"
```

要求 `figures/` 或特定命名时，对照 `required_files` 检查路径。图注和图件保持同一编号。只交外部成图时，另附来源脚本和图形数据。

- 看 `figure_composite.png` 的全局一致性，再放大查看各张 PDF 或 PNG。逐图检查标签、刻度、配色、原始点和误差线。`accessibility-audit.json` 的索引对应工作目录下的灰度与色觉模拟预览。
- 从 `figure_data_summary.csv` 和 `data-provenance-audit.json` 核对绘图值、分组、配对数及缺测。逐一比对 `figure-captions.md`、`figure-descriptions.md` 和导出文件。
- 复画时使用相同字体与绘图库。程序先核对绘图数据，再比较 PNG 和联图。外部成图需要随附其原始绘图方法。

先看 `validation.json` 和 `run-manifest.json`。核对实际文件、当前输入和本次构建记录。工单要求复现或关键结果有疑点时，按[复核说明](references/domain-rules.md)单独重算。

```bash
python3 -B "$OUT/verify_delivery.py" --input-dir "$INPUT" --with-domain --report "$WORK/delivery-review.json"
```

## 四、交付与修正

- 对照 `result.json` 和 `delivery-review.json`。只有必交件齐全且 `complete` 为真时才报告完成。
- 核实实测零、空组合和无效值的区别。密集分组省略逐格 NA 时，图注应指向缺口明细。
- 只对能定位的问题修正一轮，输入改变后重新 `init`。仍有缺口时交付已核实部分，列明限制和文件位置。
