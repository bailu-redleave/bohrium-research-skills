---
name: academic-slide-editor
description: 按修订意见编辑已有学术 PPTX，精简指定段落，原位替换图片、表格和图表数据，保留其余页面与讲稿。适合组会更新、答辩修改和基于材料补页。
license: MIT
metadata:
  version: "3.3.2"
---

# 学术演示稿修订

先读任务、修订意见和输出要求。把每项意见落实到页码、原对象和依据，例如“第 2 页表格和柱状图同步更新产率”。标题写本页结论，细节留给讲稿。交付时先给出修改后的文件和页码。

## 1　找到原稿和修改位置

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
```

查看 `/app/work/corpus-digest.md` 和 `pptx-inventory.json`。逐页清单里的 `objects[].id` 对应 `shape_id`，表格有 `cells`，图表有 `labels` 和 `series`。用修订意见中的短语与清单原文交叉定位，检查同一数据是否还出现在标题、讲稿或图表中。

## 2　写入修订并核对

以 `/app/work/deck-spec.starter.json` 为底稿，另存为 `/app/work/deck-spec.json`。原稿模式为 `edit_existing`，`starting_deck_rel` 填相对输入目录的路径。`slides` 列出有改动的页，页码从 1 起，`slide_count_target` 是成稿总页数。

下面的单页示例将跨格式片段的数字替换为新读数。整份可运行规格见[样例 JSON](assets/deck-spec-template.json)。

```json
{
  "slide_number": 1,
  "edit_reason": "根据复核记录更新基线回收率",
  "patches": [{"shape_id": 3, "old": "91.2%", "new": "93.6%"}],
  "source_anchors": [
    {"source_rel": "source.md", "locator": "Update", "quote": "Recovery 93.6% at baseline."}
  ]
}
```

按改动选用字段，避免把整页重新写一遍。

| 任务 | 在该页填写 |
|---|---|
| 精准改字 | `patches` 里的 `old` 取该段中唯一的完整短语，`new` 给替换值。同一段可带手动换行或动态域，短语限于一段连续的普通文字。 |
| 精简多段正文 | `operation: "replace_paragraphs"`，`old` 填该框全文，`new` 用 `\n` 分行，按原顺序保留所需段落。 |
| 更新表格 | `operation: "replace_cell"` 加 `cell: [2,1]`、`old`、`new`。行列从 0 起，合并格取左上角。 |
| 换图 | `operation: "replace_image"` 加 `shape_id` 与 `image_rel`，在旧图框内等比居中。已裁图需要重新取全图时填 `reset_crop: true`。 |
| 原生图表 | 在页级 `chart` 里填写 `shape_id`、原 `expected_labels`、数据文件 `source_rel`、分类列 `category` 与列名数组 `series`。 |
| 讲稿和补页 | 省略 `speaker_notes` 保留原讲稿。补页填 `action: "append"`，从原稿末页的下一页连续编号。 |

更新数值时把单位和比较对象一并核对。标题、讲稿和数字变更写 `source_anchors`。新图与图表可直接按文件核验。需要从材料新建时用 `from_template`，逐页字段见操作细节。额外结果字段写入 `contract_fields`。

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_pptx_deck.py /app/output /input
```

先看 `slide-diff-report.md`，再对照 `/app/work/before_after_diff.png` 和 `slide-diff-ledger.json`。检查改动处的强调、上下标、链接、单位与图例，核对其余页面。最终回复写清修订页、关键变化和可编辑 PPTX 路径。

## 3　区分成稿与待核稿

查看 `validation.json`、`result.json` 和 `page-audit.json`。核对 `/app/work/deck_contact_sheet.png`，再放大疑似错位的预览页。`REVIEW` 代表可读待核稿，不能报告全部完成。

证据不足的修改保留原页。逐页说明 `withheld_pages`，并核对备份、原文、单位和 `reopened_match`。只针对可定位的问题修正一轮。缺少源文件、目标不唯一或文稿损坏时，先说明阻断原因。按工单注明实际交付文件、受影响的页码和预览缺口。

环境使用 Python 3.9+、python-pptx 和 Pillow。完整预览使用 LibreOffice 和 PyMuPDF。字段与本地复现见[操作细节](references/domain-rules.md)和[样例](examples/minimal-demo/README.md)。
