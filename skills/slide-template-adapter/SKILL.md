---
name: slide-template-adapter
description: Non-blocking academic presentation template and master/layout adaptation engine supporting 4:3-to-16:9 full-object cross-template migration (`migrate_from_starting`) and fresh template authoring (`from_template`) via python-pptx. Preserves 100% of target master XML, fonts, color themes, and footers; recalculates safe content margins for native tables, native charts, pictures, and textboxes with zero aspect-ratio distortion; normalizes table column widths; protects titles/footers in body-only PDF overflow fixfit; and outputs deck_contact_sheet.png plus template-adaptation-audit.json.
license: MIT
metadata:
  version: "3.1.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 学术 PPT 模板适配与跨版式迁移引擎（Slide Template Adapter v3.1）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点目标母版与源稿 (`init`) → 4:3→16:9 全对象迁移或按母版适配 → 渲染与母版一致性验真 (`build`)** 两命令闭环；详见 [references/domain-rules.md](./references/domain-rules.md)。

## 核心原则
1. **100% 完整继承目标母版与主题 XML**：直接打开主办方真实目标 `.pptx` 模板，严禁覆盖 `slideMasters`、`slideLayouts`、`theme1.xml` 色板、主题字体及页眉页脚占位符；表头自动读取目标母版 `accent1` 色板实现全册配色统一。
2. **4:3 → 16:9 全对象安全边距重算与零拉伸失真**：`migrate_from_starting` 模式自动将源稿全部页面、标题、要点、原生表格（比例归一化列宽，杜绝第 0 列压扁）、原生图表（保留全部类别/系列/轴/图例/数据标签）、位图（严格锁死原始长宽比与裁剪，0% 变形）、文本框及演讲备注无损迁移至目标母版安全内容带（严格避让标题带与页底页脚带）。
3. **标题/页脚零误伤 `fixfit`**：PDF 溢出检查排除页眉/页脚安全带，绝不触碰 `idx == 0` 标题、页脚/页码占位符与母版继承字号（严禁覆写成 `12 pt`），仅对正文区真实出界温和缩调（保底 `>= 13 pt`）。

## 第 1 步：盘点目标母版、占位符坐标与源稿对象（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

阅读 `/app/work/corpus-digest.md`、`pptx-inventory.json`（含目标模板各 `slide_layouts[]` 名称/占位符坐标，以及源稿各页尺寸、表格行列、图表系列与位图）与 `/input/case.json` `output_contract`。当 `/input/` 同时包含源稿与目标模板时，`init` 自动预填 `mode: "migrate_from_starting"` 及逐页迁移骨架。

## 第 2 步：编排跨模板迁移或适配规格（`deck-spec.json`）
- **`mode: "migrate_from_starting"`**（推荐用于 4:3→16:9 或旧模板→新母版全册迁移）：
  - 指定 `template_rel`（目标 16:9 母版）与 `starting_deck_rel`（源 4:3 演示稿）；
  - `slides[]` 每页设 `source_slide`（1-based）：可留空 `bullets` 直接无损承接源页要点/原生表/原生图表/图片/备注，也可显式填入精炼 `bullets[]`（自动压缩过密旧页）、覆盖 `title`/`layout_index`/`speaker_notes`/`source_anchors[]`；设 `footer_text` 可统一填充目标母版页脚占位符。
- **`mode: "from_template"`**（从论文/材料直接套用目标母版）：
  - 逐页映射真实 `layout_index`，支持 `media_side: "left"|"right"`、`image_rel`、`pdf_crop`、原生 `table`/`chart`，以及单页 `transfer_from_slide`。

## 第 3 步：非阻断构建、母版继承审计与视觉验真（`build`）

```bash
python3 "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_pptx_deck.py /app/output /input
```

默认非阻断收敛（退出码 `0`，软提示写入 `validation.json["warnings"]`），自动交付：
- 契约对齐的适配版 `.pptx`、真 PDF、逐页 PNG（支持 `pdftoppm` + `PyMuPDF` 双后端）与 `deck_contact_sheet.png`（同步写入 `/app/work/` 与 `/app/output/`）
- **`template-adaptation-audit.json`** 与 **`template-adaptation-report.md`**（核验 `master_theme_xml_unchanged`、`template_dimensions_match`、`aspect_ratio_adapted`、`title_hierarchy_preserved`、`zero_image_distortion` 与 `out_of_bounds_shapes`）
- `evidence-map.md/.csv`、`slide-plan-table.csv`、`speaker-notes.md`、`slide-diff-ledger.json`、`result.json`、`validation.json` 与 `verify_pptx_deck.py`

目检 `/app/output/deck_contact_sheet.png` 与 `template-adaptation-audit.json`，确认母版层次完整、零拉伸失真、零越界重叠后交付。
