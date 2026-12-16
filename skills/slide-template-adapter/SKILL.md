---
name: slide-template-adapter
description: 将学术 PPTX 迁移到指定母版和版式，支持宽屏与标准屏互转、逐对象排版、原生图表和表格、图片裁切、超链接与讲稿，也可根据论文和数据直接套用模板。
license: MIT
metadata:
  version: "3.3.3"
---

# 学术演示稿模板适配

先确认目标模板、源稿、展示比例、听众和交付文件名。打开目标模板创建页面，沿用其母版、主题和版式。优先让读者在原有顺序中看清结论、图表和注释。

## 1　盘点模板与原稿

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
```

阅读 `/app/work/corpus-digest.md` 和 `pptx-inventory.json`。目标模板的 `masters[].layouts[].placeholders` 给出类型、`idx` 与坐标，原稿各页 `objects[].id` 给出源对象编号。区分目标版式和模板里的示例页。

## 2　迁移内容并复核

将 `/app/work/deck-spec.starter.json` 另存为 `/app/work/deck-spec.json`。先核对两个文件名。整册按原顺序迁移时，可直接用以下最小规格，把文件名换成实际输入。

```json
{
  "mode": "from_template",
  "starting_deck_rel": "starting.pptx",
  "template_rel": "template.pptx",
  "slides": []
}
```

`slides` 留空时引擎逐页选择版式并分配内容。需要指定版式、调整顺序或安排多图时，按成稿顺序列出每个源页一次。下例将源稿第 1 页的两个对象放入目标的左右栏。其他页可写成 `{"source_slide": 2}`。见[完整映射样例](assets/deck-spec-template.json)。

```json
{
  "source_slide": 1,
  "master_index": 0,
  "layout_index": 3,
  "slots": [{"shape_id": 3, "idx": 1}, {"shape_id": 4, "idx": 2}]
}
```

- `source_slide` 从 1 起，母版和版式索引从 0 起。`layout_name` 可按名称选择版式，也可与索引一起确认版式。
- `shape_id` 取源页对象编号，`idx` 取目标占位符编号。自由文本标题可用 `title_shape_id` 标明。
- 模板改过页幅时，先在清单中检查标题、正文和左右栏的边界。若继承的占位符超出画布，`from_template` 只在新建页面上按越界方向成组收进画布。原母版、版式文件和显式指定的比例框保持不变。对照 `slide-diff-ledger.json` 中的 `inherited_slot_emu`、`slot_emu` 和 `actual_emu` 查看原框、修正框和成品位置。版式或母版边缘有固定文字横幅时，按实测高度为它留位。仅自动处理横跨页宽七成以上且高度不超过两成的顶部或底部横幅。角标、图形徽标和长文另行目视核对。
- 版式可用区域不足时，以 `box: [0.06,0.24,0.40,0.58]` 代替 `idx`。四个数依次是左、上、宽、高占整页的比例。先留标题与页脚，再安放图文。
- 多对象页先保证阅读顺序。表格检查列宽与合并表头，图表检查分类顺序和数值轴，图片看裁切边缘。原讲稿随页迁移。
- 根据论文新建时，保留 `template_rel` 并省略 `starting_deck_rel`，按页给出标题、要点、讲稿和来源。额外结果字段写入 `contract_fields`。

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_pptx_deck.py /app/output /input
```

对照 `template-adaptation-audit.json` 核对尺寸、母版、版式和每页对象数。`slide-diff-ledger.json` 可追到每个对象的源编号与目标位置。打开 `/app/work/before_after_diff.png`，对照原稿检查断词、图例、表头和徽标。最终回复说明成稿页数、模板、关键布局调整和文件路径。

## 3　区分成稿与待核稿

查看 `validation.json`、`result.json` 和 `page-audit.json`。核对 `/app/work/deck_contact_sheet.png`，再放大疑似错位的预览页。`REVIEW` 代表可读待核稿，不能报告全部完成。

逐页核对母版、图表、备注和对象数量。没有完成回读时，不宣称所有对象已核实或零失真。只针对可定位的问题修正一轮。缺少源文件、目标不唯一或文稿损坏时，先说明阻断原因。按工单注明实际交付文件、受影响的页码和预览缺口。

环境使用 Python 3.9+、python-pptx 和 Pillow。完整预览使用 LibreOffice 和 PyMuPDF。字段与本地复现见[操作细节](references/domain-rules.md)和[样例](examples/minimal-demo/README.md)。
