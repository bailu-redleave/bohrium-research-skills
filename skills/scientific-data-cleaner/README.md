# 科研转录表清洗与质控

版本 3.4.1 · MIT

把带有乱码、混合单位、缺失码和疑似重复的科研转录表整理成可追溯的分析表。逐条保留原始行去向，复核真实零值、检出限和单位。

## 本地试用

在技能根目录运行。末项填写一个新的或空的外部目录。Windows 可将 `python3` 换成 `python`。

```bash
python3 -B examples/run_demo.py ../demo-01
```

合成水质表有 7 条转录记录。字典允许把 S-001 和 s 001 视为同一标识，按完整度合并后得到 6 行。500 ug/L 换算为 0.5 mg/L，实测 0 保留，pH 16.8 带越界标记。

在 `output/cleaned/published_aggregate_cleaned.csv` 查看 S-003 至 S-006，再用 `output/record-map.csv` 找到前两行的去向。`replay/` 中的清洗表和审计记录应与初次输出一致。

运行环境为 Python 3.9+ standard library。
随包示例把输入、工作文件和交付物分开放在 `input/`、`work/` 和 `output/`。命令会检查产物，失败时保留现场，便于定位原因。

## 使用自己的材料

按照 [SKILL.md](SKILL.md) 初始化并编辑本次规格。可对照[规格示例](assets/clean-spec-template.json)和[字段说明](references/domain-rules.md)填写。

- [复核指南](REVIEWER_GUIDE.md)介绍从哪一份结果开始看。
- [测试说明](benchmarks/BENCHMARK.md)列出回归与专项检查命令。
- [任务与交付](SUBMISSION.md)说明适用范围与使用价值。

## 本版复核重点

相同主键下按明确的保留规则合并时，逐列记录被舍弃的原值、保留值和两行位置。真实零值、未检出、低于检出限分别保留。等价单位别名不能改变数量级。
