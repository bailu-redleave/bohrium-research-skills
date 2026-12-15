---
name: academic-slide-editor
description: Non-blocking academic presentation generation and lossless localized iterative editing engine (`edit_existing` + `from_template`) via python-pptx. Automatically preserves starting_deck_backup.pptx rollback snapshots, verifies untouched slides via XML SHA-256, supports in-place table/chart updating and surgical shape/table patches without double-object overlap, normalizes table column widths, protects titles/footers in body-only PDF overflow fixfit, and renders deck_contact_sheet.png plus side-by-side before_after_diff.png and slide-diff-report.md.
license: MIT
metadata:
  version: "3.1.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 学术 PPT 生成与无损局部编辑引擎（Academic Slide Editor v3.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点原稿与对象 ID (`init`) → 局部无损修订或按母版生成 → 渲染视觉对比与验真 (`build`)** 两命令闭环；详见 [references/domain-rules.md](./references/domain-rules.md)。

## 核心原则
1. **零连带破坏与一键可回退**：`edit_existing` 模式下仅修改 `slides[]` 列出的目标页，自动将原始起始稿备份为 `starting_deck_backup.pptx`（同步写入 `/app/work/` 与 `/app/output/`），并通过逐页 XML/图表/图片 SHA-256 验证所有未改页 100% 保持原样。
2. **原地更新表/图防叠层**：编辑已有表格或图表页时，引擎自动识别原表/原图并原地替换或更新数据（采用比例归一化列宽与母版主题色，杜绝新旧表格重叠与第 0 列压扁），并支持 `shape_patches` / `table_patches` 单元格级微调。
3. **证据逐字锚定与安全防溢出**：每项更新数值与引文均通过 `snap_quote_5level` 回溯至 `/input/`（含起始 `.pptx`、CSV 与论文）；`fixfit` 严禁触碰 `idx == 0` 标题、页脚/页码占位符与未改页，正文保底 `>= 13 pt`，绝不破坏母版层次。

## 第 1 步：盘点起始稿、形状/表/图 ID 与新数据（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

阅读 `/app/work/corpus-digest.md`、`pptx-inventory.json`（含每页 `shape_id`、表格行列预览、图表系列与母版版式坐标）及 `/input/case.json` `output_contract`（明确输出 `.pptx` 文件名与必交字段）。

## 第 2 步：编排局部修订或生成规格（`deck-spec.json`）
- **`mode: "edit_existing"` + `starting_deck_rel`**（局部迭代修订）：
  - **精简过密页**：在目标 `slide_number` 写入精炼 `title` + `bullets[]`（`<= 6` 条，支持 `"关键词: 结论"` 自动加粗引导词）；
  - **原地更新表格/图表**：在含旧表的页传 `table`（`{"source_rel": "updated_data.csv", "columns": [...]}` 或 `{"headers": [...], "rows": [...]}`），引擎自动移除旧表并在同安全区写入更新后的原生可编辑表；含旧图的页传 `chart` 原地 `replace_data`；亦可用 `shape_patches` / `table_patches` 精准微调；
  - **追加新页**：指定大于原页数的 `slide_number` 与目标 `layout_index`，自动继承起始稿母版版式；
  - **每页附带**：`narrative_role`、`edit_reason`、`speaker_notes`（字符串或 `{"transition","emphasis","backup"}`）、`source_anchors[]`、`verified_metrics[]` 与 `uncertainty_note`。
- **`mode: "from_template"` + `template_rel`**（从零按母版生成）：支持 `media_side: "left"|"right"`、等比锁死 `image_rel`、`pdf_crop`、原生 `table`/`chart`。

## 第 3 步：非阻断构建、前后视觉对比与独立验真（`build`）

```bash
python3 "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_pptx_deck.py /app/output /input
```

默认非阻断收敛（退出码 `0`，软校验记入 `validation.json["warnings"]`），自动产出：
- 契约对齐的可编辑 `.pptx`、`starting_deck_backup.pptx`、真 PDF 与逐页 PNG（支持 `pdftoppm` + `PyMuPDF` 双后端）
- **`before_after_diff.png`**（编辑前后逐页并排视觉对比图 + 像素变化率徽章）与 **`deck_contact_sheet.png`**
- **`slide-diff-report.md`**、`slide-diff-ledger.json`、`evidence-map.md/.csv`、`speaker-notes.md`、`result.json`、`validation.json` 与 `verify_pptx_deck.py`

目检 `before_after_diff.png` 与 `deck_contact_sheet.png`，确认未改页零漂移、修订页零重叠溢出且表格数据精准同步后即可收尾。
