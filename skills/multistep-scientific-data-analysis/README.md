# 多步骤科研数据分析

版本 3.4.1 · MIT

把科研表格的清洗、联表、派生变量、统计、图表和报告串成可复查的流程。逐行跟踪数据去向，逐项记录分析分母，按指标名称把结果填入报告。

## 本地试用

在技能根目录运行。末项填写一个新的或空的外部目录。Windows 可将 `python3` 换成 `python`。

```bash
python3 -B examples/run_demo.py ../demo-04
```

合成剂量表共 15 行。两条对照组记录的数值相同，缺少试件编号，示例保留两行。响应值 45 被标记，主分析仍使用全部观察，另列敏感性结果。

在 `output/analysis-report.md` 核对平均响应 17.11，再从 `output/report-bindings.csv` 找到全精度来源。查看等级相关和组间比较各自的分析分母。

运行环境为 Python 3.9+ standard library with sqlite3. Optional SciPy, NumPy and Matplotlib。
随包示例把输入、工作文件和交付物分开放在 `input/`、`work/` 和 `output/`。命令会检查产物，失败时保留现场，便于定位原因。

## 使用自己的材料

按照 [SKILL.md](SKILL.md) 初始化并编辑本次规格。可对照[规格示例](assets/pipeline-template.json)和[字段说明](references/stats-and-cleaning-rules.md)填写。

- [复核指南](REVIEWER_GUIDE.md)介绍从哪一份结果开始看。
- [测试说明](benchmarks/BENCHMARK.md)列出回归与专项检查命令。
- [任务与交付](SUBMISSION.md)说明适用范围与使用价值。

## 本版复核重点

在 `compare_metrics` 逐列对应单行 SQL 结果和指标键。空值或多行保留待核状态。联表遇到重复键时，仍可从独立来源执行不依赖主表的统计。
