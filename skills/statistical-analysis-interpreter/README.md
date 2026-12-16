# 科研统计分析与结果解读

版本 3.4.1 · MIT

对 CSV、TSV、JSON 和 SQLite 进行描述统计、组间或配对比较、相关、列联分析与回归。按独立样本核对分母，报告效应量、区间、多重比较和敏感性结果。

## 本地试用

在技能根目录运行。末项填写一个新的或空的外部目录。Windows 可将 `python3` 换成 `python`。

```bash
python3 -B examples/run_demo.py ../demo-02
```

12 条合成配方数据都在第 28 天测量。示例计算强度描述统计、水泥用量与强度的 Pearson 相关，以及三组的 Welch 方差分析。两项主检验共用一个假设族。

检查 `output/sample-accounting.csv` 每项的 12 条有效记录，再读 `output/statistical-report.md` 中的效应和区间。用水量也随配方变化，单独的水泥用量效应无法从这组比较识别。

运行环境为 Python 3.9+ standard library with sqlite3. Optional NumPy and SciPy。
随包示例把输入、工作文件和交付物分开放在 `input/`、`work/` 和 `output/`。命令会检查产物，失败时保留现场，便于定位原因。

## 使用自己的材料

按照 [SKILL.md](SKILL.md) 初始化并编辑本次规格。可对照[规格示例](assets/stats-spec-template.json)和[字段说明](references/domain-rules.md)填写。

- [复核指南](REVIEWER_GUIDE.md)介绍从哪一份结果开始看。
- [测试说明](benchmarks/BENCHMARK.md)列出回归与专项检查命令。
- [任务与交付](SUBMISSION.md)说明适用范围与使用价值。

## 本版复核重点

声明 `compare_snapshot` 时，记录数相同仍须逐值、逐重复次数核对。若状态不是 `match`，保留报告并标记 `partial`。严格构建和独立验收都要求先消除差异。
