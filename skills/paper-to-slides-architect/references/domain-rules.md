# 页面证据、版式和讲述

## 先把内容定位到来源

优先引用论文原文、图注和表头脚注。每个 `source_anchors` 条目给出 `source_rel`、`locator` 和一段足以唯一定位的 `quote`。Markdown 可用章节标题，纯文本可用 `L8-L10`，PDF 和演示稿按从 1 开始的物理页号、幻灯片号定位。相同短语在多处出现时，缩小到具体页或行。扫描页识别不清时，先回看原页再引用。

```json
{
  "source_anchors":[
    {"source_rel":"report.md","locator":"L5","quote":"East recorded 12 mm."},
    {"source_rel":"report.md","locator":"L6","quote":"West recorded 18 mm."}
  ],
  "claim_links":[{"text":"East recorded 12 mm.","anchor":1}],
  "chart":{
    "source_rel":"rain.csv",
    "category":"Site",
    "series":["Rain (mm)"],
    "kind":"column",
    "axis_title":"Rain (mm)",
    "require_all_cells":true,
    "evidence":[
      {"label":"East","series":"Rain (mm)","unit":"mm","anchor":1},
      {"label":"West","series":"Rain (mm)","unit":"mm","anchor":2}
    ]
  }
}
```

`anchor` 从 1 开始，对应本页引文顺序。数字还要核对组别和相邻限定词。均值、误差类型、误差大小、比较方向、阈值和单位共同决定含义。遇到引文与数据表冲突时，在本页写明保留的证据范围。

## 选择可编辑对象

- `table` 接受 `headers` 与 `rows`，也可指定 `source_rel` 和 `columns`。读取数据表时默认保留全部行。过长时分成多页，按 `start_row` 和 `max_rows` 选择，第一条数据编号为 1。每页重复列名和单位。
- `chart` 用于需要编辑的柱形图、条形图和折线图。用 `category`、`series`、`kind` 和 `axis_title` 标识类别、系列、图型与量纲。若原值 0.72 表示 72%，可用 `value_scale` 的 `fraction` 与百分比格式。原值已为 72 时，在列名和轴标题写明单位，数字格式用 `General` 或普通数值。
- `pdf_crop` 给出 `source_rel`、`page` 与 `rect_pt`，矩形按页面左上角起算的点坐标提供。配同页引文和 `caption`，检查坐标轴、色标与必要脚注均在裁切范围内。已准备的图件用 `image_rel`。
- `kpi_cards` 可给出最多四个简短的 `label` 与 `value`，配有依据的 `delta`。`media_side` 控制左右图文顺序。讲解数据时优先给主图足够空间，避免标题和图注复述同一内容。

## 模板与讲述

指定模板时先阅读 `pptx-inventory.json`，确认页面比例、母版、可用版式及占位符。按模板设置 `master_index`、`layout_index`、`body_idx` 或 `media_idx`。无模板时使用内置宽屏版式。对已有演示稿做局部修改时，`edit_existing` 要明确 `starting_deck_rel` 及目标页，避免对同一对象同时做局部替换和整页改写。

`speaker_notes` 可写成段落，或分为 `transition`、`emphasis` 和 `backup`。明确哪些内容口述，哪些留作问答。先填必须保留的 `seconds`，剩余可讲时间分配给未指定时长的页面。对照 `talk-timing.csv` 的计划秒数和估计口述时间排练。

## 渲染与交付

1. 逐页检查成稿中可编辑表格、图表缓存和内嵌工作簿。还要对照脚注与证据表，确保数据含义正确。
2. 查看 PDF 和逐页 PNG。自动缩字只在试渲染后改善版面时保留，密集页面优先精简或拆页。缺少渲染器时记录未核实的视觉问题。
3. 从其他讲稿计划复用页面时建议更新 `case_id`。若旧计划保留历史编号，以当前输入清单和工单为准，逐页重新核实证据，编号对应关系记录在 `validation.json` 的 `plan_binding`。
4. `passed` 表示结构与当前检查的结果。还要看 `review_required` 和 `run-manifest.json` 的 `complete`。只有完成本轮要求的交付文件才进入本轮清单。

[生成与独立核验命令](../SKILL.md)

## 表格原文与预览核对


原生 CSV 表格可用 display_headers 逐列标示显示名。单位不符或重名时保留原列名并标记复核。对照 table-cell-audit.csv 检查源记录序号、字段、页码和成稿单元格。render_checks 记录本次 PDF 页数及未计入的旧预览。

## 文件与领域验收

主流程先检查当前清单、必交件和输入输出摘要，再用 `--with-domain` 调用当前构建生成的领域脚本。验收明细保存在工作目录的 `delivery-review.json`。文件缺失或摘要变化时，检查失败并跳过领域脚本。

带 `--allow-review` 时只允许结构可读且无交付错误的待核稿通过文件层检查，`review_required` 和 `partial` 仍须报告。发布复核去掉此选项。
