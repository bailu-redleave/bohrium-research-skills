# 从研究论文制作学术演示稿复核指南

在技能根目录执行下列命令。它会新建示例目录、生成交付物并运行校验。

```bash
python3 -B examples/run_demo.py ../review-08
```

## 从成品回到输入

合成论文示例用三页说明研究设计、两种方法的回收率和放大试验的限制。两项回收率 91.4% 和 72.0% 放入可编辑表格，讲稿共安排 120 秒。

查看 `output/recovery.pptx` 第 2 页的原生表格，并在 `output/evidence-map.csv` 中定位摘要原句。`output/talk-timing.csv` 给出每页时段。若有渲染器，再与 `output/recovery.pdf` 逐页比对。

- 在 `deck_contact_sheet.png` 检查整套节奏，再放大 PDF 或逐页 PNG 看标题、图表标签、脚注与裁切。打开 PPTX 确认表格、图表与讲稿可以继续编辑。
- 对照 `evidence-map.csv`、`claim-source-map.json` 与 `chart-data-audit.csv` 检查页码、关键数值、图表缓存和内嵌工作簿。用 `page-audit.json` 复核表格与版式。
- 对照 `talk-timing.csv` 和 `speaker-notes.md` 排练。`review_required` 为真时，按提示修正证据、内容或布局。只做结构校验的草稿应注明预览缺口。

## 换一组条件再检查

交换两组结果或只改内嵌工作簿的一个单元格，检查读回审计。用超过八行的表检查内容是否齐全，再核对每页计划时间和总预算。

在工作副本中改动输入后重新初始化。改动规格后重新构建。最后检查 `validation.json` 与 `run-manifest.json`，再用 [SKILL.md](SKILL.md) 的独立命令复核。

文件校验能确认本次记录的输入和产物是否变化。研究设计、来源选择及结论范围还需结合原文和任务判断。

## 边界复核

从四条记录中选中间两条，核对原生表格、逐格审计与页内范围。单独反转备注里的不等号，再验证系统指出阈值方向错误。
