# 科研数据可视化与图注

版本 3.4.2 · MIT

双因子柱形图超过 36 个组合且存在缺测时，图注会说明缺口数，并引导读者查 `figure_data_summary.csv` 中的 `detail_kind=empty_cell`。图中空白不能直接读作实测零。36 个组合以内仍逐格标注 NA。

从 CSV、TSV、JSON 或 SQLite 绘制科研图。按研究设计选择趋势、配对、分布和相关图，保留有效样本数、单位、误差定义、图注和可重画的绘图数据。

## 本地试用

在技能根目录运行。末项填写一个新的或空的外部目录。Windows 可将 `python3` 换成 `python`。

```bash
python3 -B examples/run_demo.py ../demo-03
```

10 条合成配方记录按用水量分为两组。散点图比较水泥用量和强度，箱线图比较组内分布。两组各有 5 条记录，箱线图叠加原始点。

先打开 `output/figure_composite.png`，再到 `output/figure-captions.md` 和 `output/figure_data_summary.csv` 核对组别和中位数。`work/accessibility_audit.png` 供缩小与灰度检查。

运行环境为 Python 3.9+ with Matplotlib and Pillow for full rendering. Optional SciPy。
随包示例把输入、工作文件和交付物分开放在 `input/`、`work/` 和 `output/`。命令会检查产物，失败时保留现场，便于定位原因。

## 使用自己的材料

按照 [SKILL.md](SKILL.md) 初始化并编辑本次规格。可对照[规格示例](assets/viz-spec-template.json)和[字段说明](references/domain-rules.md)填写。

- [复核指南](REVIEWER_GUIDE.md)介绍从哪一份结果开始看。
- [测试说明](benchmarks/BENCHMARK.md)列出回归与专项检查命令。
- [任务与交付](SUBMISSION.md)说明适用范围与使用价值。

## 本版复核重点

查 `correlation-cells.csv` 的有效配对数和状态。常数列与不足三个完整配对分别标注，空格不填零。对每张图另查分辨率、色阶下的文字对比度及模拟预览。
