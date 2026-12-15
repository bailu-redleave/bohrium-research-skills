# 学术 PPT 生成与无损局部编辑引擎（`academic-slide-editor` v3.1.0）

## 好任务
科研人员在组会汇报、中期考核、答辩与评审中，极少每次从零重做整套 PPT，更多是对已有起始稿（`starting_deck.pptx`）进行高频迭代：压缩某页过密的实验方法文字墙、按最新实验表（CSV）替换旧版表格或图表数值、插入新图或追加结论页，同时必须确保未改动的封面、背景页与图表页丝毫不被误伤，并且每轮修改都能清晰审计、随时回退。现有通用 Agent 在该场景下常出现五大失败：改一页时重写整稿破坏母版与页脚、在新旧表格同一位置叠加出两张重影表、PDF 溢出修复把母版 32pt 标题与页脚全压成 12pt、多列窄表第 0 列被算成 1 EMU 隐形消失，以及改后无备份、无逐页视觉前后对照。本题旨在打造一套「可回退、零连带破坏、原地无损更新、前后视觉可核验」的学术 PPT 局部编辑与生成引擎。

## 好作品
本 Skill 采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，领域规范见 [references/domain-rules.md](references/domain-rules.md)），核心流程、输入输出与适用条件如下：
1. **深度对象盘点（`init`）**：解析 `/input/` 下起始稿 `.pptx`、母版模板、CSV 数据表与论文素材，完整列出每页 `shape_id`、表格行列内容、图表类别与系列值、占位符坐标及 `case.json` 契约要求，自动预填 `edit_existing` 规格草稿并写入诚实 `partial` 检查点。
2. **局部无损修补与可回退架构（`build`）**：
   - **自动回退快照与未改页加密验真**：编辑前自动保留 `starting_deck_backup.pptx`（同步写入 `/app/work/` 与 `/app/output/`），对原稿每页计算 XML/图表/图片 SHA-256 指纹并在编辑后逐页复核，确保所有未列页 `all_xml_identical = true`。
   - **原地无损更新表/图/图片与精准补丁**：对含旧表的目标页自动原地替换并写入采用 **CJK 加权比例归一化列宽**（杜绝第 0 列压扁）与母版主题色的原生可编辑表；对含旧图/旧图片的页执行原地 `replace_data` 或 `update_or_add_picture` 防重叠；支持跨 OOXML run 边界的 `shape_patches`、`table_patches`、无正文占位符页的 TextBox 智能回退更新、安全删页（`delete: true`）与 Markdown `**加粗**` 自动转原生粗体 run。
   - **标题/页脚/母版零误伤 `fixfit` 与零裁切排版**：引入 `set_shape_rect` 四坐标安全更新杜绝双行标题上切；彻底修复 `fixfit_pdf_overflow` 误把母版边缘装饰当溢出并将 `None` 继承字号覆写成 `12pt` 的缺陷——排除页眉/页脚安全带，严禁触碰 `idx == 0` 标题、页脚/页码占位符与未改页，仅对修订页真实出界正文温和微调（下限 `13 pt`）。
   - **双视图视觉审验与全量溯源**：通过 LibreOffice + `pdftoppm`/`PyMuPDF` 双后端渲染编辑前后预览，自动拼合 **`before_after_diff.png`**（并排展示编辑前后画面与像素变化率）与 **`deck_contact_sheet.png`**，同步交付 `slide-diff-report.md`、`slide-diff-ledger.json`、`evidence-map.md/.csv`、`speaker-notes.md`、`delivery-hashes.json`、`result.json` 与独立核验脚本 `verify_pptx_deck.py`。
3. **适用条件与边界**：支持 Python 3.9+（核心依赖 `python-pptx` / `Pillow`，缺省可降级标准库 OpenXML 写入）；真 PDF/PNG 与前后对比图渲染依赖 LibreOffice 环境，缺失时诚实标注状态而不伪造。技术结构校验不替代对科研结论本身的科学评审。

## 好效果
全部验证均在离线合成起始稿、数据表及本地盲测靶场（`mock_09_slide_editing`：对 5 页含过密第 3 页、过时第 4 页表格与第 5 页原生折线图的 `starting_deck.pptx` 实施局部精简、表格更新与追加第 6 页结论，未接触平台隐藏案例）中完成：
- **对比基础 Agent / v3.0 基线**：
  - 彻底消除 `fixfit_pdf_overflow` 误触发与毁灭标题/页脚字号层次问题（标题 100% 保持母版继承，不再触发 3 轮无意义 PDF 重渲）；
  - 彻底修复表格列宽公式在多窄列场景下把第 0 列压成 1 EMU 的排版缺陷；
  - 新增起始稿旧表原地替换（0 双表重叠）、未改页 XML SHA-256 守卫、`before_after_diff.png` 编辑前后视觉对比联图与全中文规范交付文档。
- **确定性检验结果**：全部 **7/7** 项离线回归单元测试（含工作流、v3.0 及 v3.1 新增的 `fixfit` 标题/页脚保护、比例列宽、`set_shape_rect` 防归零、原地替换旧表与旧图片防叠层、跨 run 局部文字补丁、无占位符 TextBox 回退编辑、安全删页、未改页 XML 哈希守卫与 `before_after_diff.png` 生成测试）100% 通过（0 skip）；**6/6** 项 `--strict` 对抗消融探针全部命中；本地盲测靶场以 `warnings=0` 端到端生成 `edited_seminar_deck.pptx`、`starting_deck_backup.pptx`、`slide-diff-report.md`、`deck_contact_sheet.png`、`before_after_diff.png` 与 `delivery-hashes.json`，逐页目检确认未改页 1/2/5 零漂移（`pixel_diff=0.0%`）、第 3 页清爽无溢出、第 4 页单表更新无重影、第 6 页新增结论完整，`verify_pptx_deck.py` 与 14 门禁 `preflight_skill.py` 均 0 错误 0 警告。
