---
name: slide-template-adapter
description: Adapt existing academic PPTX decks onto a target organizer template while preserving target slide masters, layouts, aspect ratio, native editable charts/tables, bounded image crops (preserve_crop), speaker notes, usable-seconds pacing, and automatic PDF fixfit overflow protection.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 学术 PPT 模板与格式适配引擎（Slide Template Adapter v2.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点源稿与目标母版 (`init`) → 映射版式与无损迁移对象 → 构建、自动 `fixfit` 防溢出与逐页复核 (`build`)** 两命令闭环；详尽字段字典（`transfer`、`preserve_crop`、`claim_links`、结构化讲稿与 `fixfit`）见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **严格继承目标母版与版式**：以 `mode: "from_template"` + `template_rel` 打开目标模板，仅选用模板真实 `master_index` / `layout_index` / 占位符（`body_idx`、`media_idx`），严禁覆盖主题配色、页眉页脚、Logo 或强行改写画布比例。
2. **原生对象无损迁移**：通过 `transfer: {"slide": k, "shape_id": id}` 从 `starting_deck_rel` 迁移原生图表（保留内嵌工作簿、图例位置与轴顺序）、无合并单元格表格与原图（裁剪图复核后显式设 `preserve_crop: true`）；旋转/翻转/蒙版图或组合图先核查再处理，不以静态截图冒充可编辑图表。
3. **证据保真与防溢出**：逐页保留源稿数值、单位（`mW`≠`MW`）、不等号方向与 `source_anchors[]`；跨比例（如 4:3 → 16:9）迁移后必须查真 PDF 预览并由 `fixfit` 自动收敛文本溢出，严禁拉伸图片或文字出界。

## 第 1 步：盘点目标模板版式与源稿对象清单（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

只首次复制规格（勿覆盖修订）。阅读 `/app/work/corpus-digest.md` 与 `/app/work/pptx-inventory.json`，完整比对目标模板画布尺寸、全部母版 `layouts` 与占位符 `idx`，以及源稿每页的 `shape_id`、图表/表格/图片对象和讲稿，核对 `/input/case.json` `output_contract` 要求的输出 `.pptx` 文件名。

## 第 2 步：编排模板映射与对象迁移规格（`deck-spec.json`）
- 顶层填写 `mode: "from_template"`、`template_rel`（目标模板）、`starting_deck_rel`（待适配源稿）、`slide_count_target` 与 `time_budget_minutes`；
- 逐页绑定目标模板的 `layout_index`（可选 `layout_name` 双锁），正文放入非保留占位符或安全 `body_box`，媒体通过 `transfer`（或 `chart`/`image_rel`/`pdf_crop`）落入 `media_idx` / `media_box`；多系列图若原图无图例，确认直接标注后再设 `transfer.direct_labels: true`；
- 完整迁移并优化每页 `speaker_notes`（支持字符串或 `transition`/`emphasis`/`backup` 结构化对象）、`seconds`（按 `usable_seconds` 控时）与 `source_anchors[]`，并在 `omitted_items`/`exceptions` 如实记录跨比例需人工复核项。

## 第 3 步：构建、自动 `fixfit` 溢出修复与视觉复核（`build`）

```bash
python3 "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_pptx_deck.py /app/output /input
```

脚本自动生成继承目标母版的 `.pptx`、导出真 PDF 并以 PyMuPDF 检查缺字、越界与图表数据一致性；**若跨比例适配导致文本溢出，自动执行最多 2 轮 `fixfit` 定点缩字收行距并重渲 PDF**。逐页目视检查渲染图确认图例、坐标轴、裁切与页序无误，按 `validation.json` 修正至 `BUILD PASS` 后简洁汇报适配结果与 `/app/output/` 清单。
