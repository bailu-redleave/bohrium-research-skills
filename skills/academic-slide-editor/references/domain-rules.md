# 学术演示稿修订操作细节

## 局部编辑

原稿每页用 `slide_number` 和 `edit_reason` 说明位置与目的。一个页面的多个修改合到同一条记录，按 `patches` 顺序执行。跨格式短语保留周围的文字与样式，长段精简使用 `replace_paragraphs`。旧串重复时加上上下文。修改已有分类图时核对 `expected_labels`，再按列更新图表缓存和内嵌数据。新增页用 `action` 为 `append`，沿用下方的新页字段。

可直接替换内嵌、未旋转的位图。对于复杂公式、动态字段和软换行，选择含完整短语的常规段落。每次以输入原稿重建，修改结果和前后值留在修订记录中。

## 依据和数据

输入文件使用相对 `/input` 的路径。`source_anchors` 每项包含 `source_rel`、`locator` 和能唯一定位的 `quote`。Markdown 用小节标题，纯文本用 `L3-L5`，PDF 用 `Page 4` 并填 `page: 4`，演示稿用 `Slide 2` 并填 `slide: 2`。图表从 CSV 或 TSV 中读取分类和系列，列名保留单位，数据列填数值。若分类或系列改名，先核对行列含义，再按需启用 `allow_category_change` 或 `allow_series_rename`。数值超出固定轴时，`allow_axis_change` 可让该轴重新取范围。

## 从材料编排新页

指定 `mode` 为 `from_template`，`template_rel` 填目标模板，`slide_count_target` 对应成稿页数。每页给出 `slide_number`、`narrative_role`、`title`、`bullets`、`speaker_notes` 和 `source_anchors`。讲稿补充对照条件、局限或过渡。用 `seconds` 计划每页时间，整稿用 `time_budget_minutes`。模板提供多个布局时，按 `layout_index`、`body_idx` 与 `media_idx` 安排标题、正文与图表。以下为可用的页对象。

```json
{
  "slide_number": 1,
  "narrative_role": "result",
  "title": "复核后的基线回收率为 93.6%",
  "layout_index": 1,
  "bullets": ["新方法的产率为 85%"],
  "speaker_notes": "分别说明回收率和产率的计算口径。",
  "source_anchors": [{"source_rel":"source.md","locator":"Update","quote":"Recovery 93.6% at baseline. New yield 85%."}]
}
```

一页可配 `image_rel`、`table`、`chart` 或 `pdf_crop` 中的一项。新表可填 `{"source_rel":"chart.csv","columns":["Method","Rate"]}`，分表用 `row_range` 指定从 1 起的闭区间。新图表可填 `{"source_rel":"chart.csv","category":"Method","series":["Rate"],"kind":"column"}`。PDF 取图填 `source_rel`、`page` 和 `rect_pt`，按左、上、右、下给出点坐标，并配同页引文和 `caption`。

## 复查顺序

1. 用 `result.json` 交付任务指定字段。文件名按契约取值，缺省使用 `academic-presentation.pptx`，也可在规格中设 `output_pptx_name`。额外自定义字段用 `contract_fields`。
2. 先看 `validation.json`，按页修正，再核对预览。`--strict` 会把过密、PDF 缺失或文字匹配异常提升为错误。`--no-preview` 用于快速结构测试。默认模式会记录视觉提醒，任务要求 PDF 时仍核验文件存在。
3. 失败的试稿和检查明细位于工作目录 `failed-draft`，以最新 `validation.json` 为准。调整规格后重新构建。输入变更时先重新执行 `init`。验证器复查演示稿结构、交付文件摘要和输入摘要。

## 按单元格和来源行核对修订


替换原生单元格时给出从零起算的 cell 数组。另用 source 的 source_rel、key、equals 和 field 指明 CSV 唯一记录，并在该页附上同一行的引用。数值引文不得截去负号或指数。按 starting_deck_backup.pptx、slide-diff-ledger.json 和逐页预览复核。被暂缓的修改须列出页码，原页不能计入已完成的修订。

CSV 依据同时核对唯一键、目标字段和实际引用行，重名或同值异组不能替代。检查 `slide-diff-ledger.json` 中各项 `reopened_match` 及图表的 `workbook_verified`。

## 待核状态与复核范围

`validation.json` 记录待核页、警告和文件结构状态。对于可读稿，`review_required` 为真时保留成稿与实际生成的预览，并标记 `partial`。必须交付的文件缺失或来源被修改时，不能报告成功。人工严验保留命令行开关。
