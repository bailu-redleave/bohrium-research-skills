# 从研究论文制作学术演示稿

版本 3.4.1 · MIT

把论文、图表与补充材料组织成可编辑 PPTX。为每页主张定位原文，核对组别、数值和单位，生成原生图表、讲者备注、时间安排和渲染预览。

## 本地试用

在技能根目录运行。末项填写一个新的或空的外部目录。Windows 可将 `python3` 换成 `python`。

```bash
python3 -B examples/run_demo.py ../demo-08
```

合成论文示例用三页说明研究设计、两种方法的回收率和放大试验的限制。两项回收率 91.4% 和 72.0% 放入可编辑表格，讲稿共安排 120 秒。

查看 `output/recovery.pptx` 第 2 页的原生表格，并在 `output/evidence-map.csv` 中定位摘要原句。`output/talk-timing.csv` 给出每页时段。若有渲染器，再与 `output/recovery.pdf` 逐页比对。

运行环境为 Python 3.9+ with python-pptx and Pillow. PyMuPDF for PDF sources. LibreOffice for slide previews。
随包示例把输入、工作文件和交付物分开放在 `input/`、`work/` 和 `output/`。命令会检查产物，失败时保留现场，便于定位原因。

## 使用自己的材料

按照 [SKILL.md](SKILL.md) 初始化并编辑本次规格。可对照[规格示例](assets/deck-spec-template.json)和[字段说明](references/domain-rules.md)填写。

- [复核指南](REVIEWER_GUIDE.md)介绍从哪一份结果开始看。
- [测试说明](benchmarks/BENCHMARK.md)列出回归与专项检查命令。
- [任务与交付](SUBMISSION.md)说明适用范围与使用价值。

## 本版复核重点

`start_row` 从第一条数据记录算起。逐格回读范围、原字段和显示名。微瓦可使用两种等价的微符号，微瓦改为毫瓦则回退原表头并要求复核。备注与正文使用相同的阈值方向检查。
