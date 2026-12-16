# 学术演示稿模板适配操作细节

## 模板与原稿

有源稿时按源页逐对象迁移，原稿内的表格、图表和组合图形作为原生对象处理。旧规格中的 `migrate_from_starting` 也可用。目标模板示例页用新的演示页替换，目标母版、版式和主题 XML 在保存后逐件核对。迁移时保留标题原文，标题为自由文本框时指定 `title_shape_id`。每个组合图形取最外层对象编号。

外链媒体、跨对象连接线和带嵌套外部依赖的图表需要单独处理。将图示整理为组，使用内嵌图片与内嵌数据。表格行列按源稿比例调整，短表居中。迁移核对记录位于 `template-adaptation-audit.json`。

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

## 模板映射和文字回读


需要按目标版式重排时用 from_template。若工单要求保留原图相对坐标、组合对象和裁剪，可选 adapt_existing。按需用 layout_map 把成稿页码字符串映射到目标版式索引。两种方式均读取原稿备注。查看 template-adaptation-audit.json 的 initial_missing、refit 和 text_readback，放大复查图内文字。

## 待核状态与复核范围

`validation.json` 记录待核页、警告和文件结构状态。对于可读稿，`review_required` 为真时保留成稿与实际生成的预览，并标记 `partial`。必须交付的文件缺失或来源被修改时，不能报告成功。人工严验保留命令行开关。
