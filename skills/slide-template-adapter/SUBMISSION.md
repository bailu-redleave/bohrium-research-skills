# 学术 PPT 模板与格式适配（v2.0）

## 好任务
将既有学术汇报幻灯片迁移至新会议/高校母版（含 4:3 ↔ 16:9 跨比例适配）时，最易出现主题母版被覆盖、图表退化为不可编辑截图、图例/轴顺序丢失、裁剪图比例拉变形及跨比例文本溢出的问题。

## 好作品
采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，详尽规则见 [references/domain-rules.md](references/domain-rules.md)）：
1. **双稿盘点（`init`）**：同时盘点目标模板母版/版式/占位符与源稿全部对象 ID、图表/表格/图片及讲稿。
2. **原生对象迁移与 `fixfit` 适配（`build`）**：严格沿用目标模板 `master_index`/`layout_index`，通过 `transfer` 无损迁移原生图表（保留内嵌工作簿、图例与轴设置）、表格与原图（`preserve_crop` 保留原图字节、矩形裁切参数与显示比例）；导出真 PDF 后由 PyMuPDF 核查溢出并自动触发最多 2 轮 `fixfit` 定点缩字/收行距修复与重渲，同时支持结构化讲稿、`usable_seconds` 控时与 `backup_qa`。
3. **独立验真**：交付继承母版的 `.pptx`、真 PDF、`page-audit.json`、`slide-diff-ledger.json`、`delivery-hashes.json`、`result.json` 与 `verify_pptx_deck.py`。

## 好效果
离线合成跨模板/跨比例夹具通过全部 17 项单元测试与 8/8 项对抗消融探针（0 失败、0 跳过），验证了原图裁切保真、原生多系列图表与图例迁移、表格迁移、结构化讲稿及 `fixfit` 溢出保护。旋转/翻转/蒙版图片按策略标记人工复核；PDF 渲染依赖 LibreOffice。
