# 学术 PPT 模板与格式适配（v2.1）

## 好任务
将既有学术汇报幻灯片迁移至新会议/高校母版（含 4:3 ↔ 16:9 跨比例适配）时，最易出现主题母版被覆盖、图表退化为不可编辑截图、图例/轴顺序丢失、裁剪图比例拉变形及跨比例文本溢出的问题。

## 好作品
采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **双稿盘点与工单置顶（`init`）**：无截断置顶展示 `slide-workorder.json`/`material.json` 并自动预填参数，同时列出目标模板母版/版式/占位符与源稿每页 `shape_id`、图表/表格合并态及图片裁剪提示，默认输出 `presentation.pptx` 并自动对齐 `output_contract`。
2. **原生对象无损迁移、多对象排布与 `fixfit` 适配（`build`）**：严格沿用目标模板 `master_index`/`layout_index`，通过 `transfer`/`transfers` 无损迁移原生图表（支持柱/条/折线/面积/饼图，保留内嵌工作簿、图例与轴设置）、含或不含合并单元格的原生表格及原图（`preserve_crop` 保留原图字节与裁剪比例）；支持原生可编辑对比表格 `table`、引导词加粗、页底来源脚注、2 轮真 PDF `fixfit` 溢出修复、结构化讲稿与整册总览图 `/app/work/deck_contact_sheet.png`。
3. **独立验真**：交付继承母版的 `.pptx`、真 PDF、`page-audit.json`、`slide-diff-ledger.json`、`delivery-hashes.json`、`result.json` 与 `verify_pptx_deck.py`。

## 好效果
离线合成跨模板/跨比例夹具通过全部 18 项单元测试与 8/8 项对抗消融探针（0 失败、0 跳过），验证了原图裁切保真、原生多系列图表与图例迁移、合并与非合并表格迁移、结构化图表引用不误杀、原生表格、引导词加粗、来源脚注、工单预填及 `fixfit` 溢出保护。旋转/翻转/蒙版图片按策略标记人工复核；PDF 渲染依赖 LibreOffice。
