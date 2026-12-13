---
name: academic-slide-editor
description: Perform surgical, evidence-grounded generation and localized object-level editing on existing academic PPTX decks (updating specific text runs, embedded chart data/workbooks, and notes while preserving untouched slides, masters, and layouts) with automatic PDF fixfit overflow protection, structured notes, and full diff-ledger auditing.
license: MIT
metadata:
  version: "2.1.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 学术 PPT 生成与对象级编辑引擎（Academic Slide Editor v2.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点源稿 (`init`) → 定位目标对象与证据 → 执行精准局部修改/生成与预览核验 (`build`)** 两命令闭环；详尽字段字典（`patches`、`chart` 改数守卫、`claim_links`、结构化讲稿与 `fixfit`）见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **未授权页面零破坏**：`edit_existing` 模式下仅修改工单点名的页面与对象，其余页面保持 XML、图表、图片与备注 SHA-256 100% 不变（由 `audit_deck` 自动守护），绝不重绘整套母版。
2. **局部改字/改数严防截断与失真**：`patches` 必须提供完整数字、正负号与完整单位（禁止替换更长数字或词的一部分）；改图表时同步更新内嵌工作簿，默认锁定分类顺序、系列名/单位与坐标轴上下界（仅工单明确授权才开 `allow_*`）。
3. **单页精简 + 逐字证据 + 控时去复读**：每页必带真实 `source_anchors[]`，数值/单位（`mW`≠`MW`）/不等号方向严格忠于原文；新生成页面遵循 `<= 6` 要点、`usable_seconds` 控时、去复读结构化讲稿与敌对 `backup_qa`。

## 第 1 步：盘点起始稿、母版与全部对象 ID（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

只首次复制规格（勿覆盖修订）。阅读 `/app/work/corpus-digest.md`（已置顶无截断展示 `slide-workorder.json`/`material.json`，并逐页列出源稿每个对象的 `shape_id`、占位符 `ph`、图表系列/图例、表格维数及图片裁剪提示），核对 `/input/case.json` `output_contract` 要求的输出 `.pptx` 文件名（默认 `presentation.pptx` 自动对齐）。

## 第 2 步：按工单选模式编写 `deck-spec.json`
- **局部编辑（`mode: "edit_existing"` + `starting_deck_rel`）**：
  - 仅列出需修改或新增的页（`slide_number`）；对现有文本框用 `patches: [{"shape_id": ..., "old": "...", "new": "..."}]` 保原样式 Run 级替换；对现有原生图表用 `chart` 传入 `shape_id`、`expected_labels` 与新 CSV/TSV；无需改备注设 `keep_notes: true`；
  - 新增或修订页可直接插入原生 `chart`、原生可编辑 `table`（`headers`+`rows` 或 CSV）、`image_rel` 或 `pdf_crop`，并保持其余未点名页 XML 字节级不变。
- **从模板新建（`mode: "from_template"` + `template_rel`）**：按真实 `layout_index` 生成页面，支持原生图表、原生表格、引导词自动加粗、页底来源脚注、结构化 `speaker_notes`（`transition`/`emphasis`/`backup`）、`omitted_items` 与 `backup_qa`。

## 第 3 步：构建、自动 `fixfit` 与视觉/防篡改复核（`build`）

```bash
python3 "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_pptx_deck.py /app/output /input
```

脚本自动输出原生 `.pptx`、真 PDF 预览、整册总览图 `/app/work/deck_contact_sheet.png`、`slide-diff-ledger.json`（含修改前后 SHA-256）、`claim-source-map.json` 与 `page-audit.json`（新建页若 PDF 溢出自动触发最多 2 轮 `fixfit` 缩字重渲）。一图通览 `deck_contact_sheet.png` 确认改字无截断、未改页零漂移，按 `validation.json` 修正至 `BUILD PASS` 后简明汇报改动与交付清单。
