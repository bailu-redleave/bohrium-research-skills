# 学术 PPT 模板适配与跨版式迁移引擎（`slide-template-adapter` v3.1.0）

## 好任务
高校答辩、国际会议与课题组汇报普遍要求将已有学术演示稿（尤其是老旧 4:3 `source_deck_4x3.pptx`）或论文素材统一适配至机构指定的 16:9 母版模板（`target_template_16x9.pptx`），同时保证整册字体层级、主题配色、页眉页脚规范一致，且原生表格、原生图表、实验图片与演讲备注无一丢失或拉伸变形。现有通用 Agent 在该任务中极易翻车：仅改前两页而忽略其余页面、重写母版破坏主题 XML、将图片直接拉伸填满宽屏导致严重形变、丢弃原生可编辑图表或表格、多列宽表把第 0 列算成 1 EMU 隐形消失，以及误用激进 `fixfit` 把母版 32pt 标题与页脚全部压扁成 12pt 并反复重渲 PDF 拖垮运行预算。本题聚焦「真母版继承 + 4:3→16:9 全对象安全边距迁移 + 零拉伸失真审计 + 标题/页脚零误伤防溢出」，交付可直接进入科研汇报流程的可编辑成品。

## 好作品
本 Skill 采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，领域规范见 [references/domain-rules.md](references/domain-rules.md)），核心架构与能力如下：
1. **双源模板/源稿全量画像（`init`）**：解析 `/input/` 下目标模板的全部 `slide_layouts[]` 名称与占位符坐标，以及源稿各页尺寸、标题、正文、原生表格行列与原生图表系列；当同时检出源稿与目标模板时自动预填 `mode: "migrate_from_starting"` 规格草稿，省去手工抄录并输出早期 `partial` 检查点。
2. **4:3 → 16:9 全对象无损迁移与模板适配（`build`）**：
   - **完整继承目标母版、页脚与色板**：直接基于目标 `.pptx` 模板实例构建，逐页语义匹配目标原生版式（`Title Slide` / `Title and Content` / `Title Only` / `Two Content`），只读提取目标 `theme1.xml` 的 `accent1` 主题色应用于迁移后的原生表格，确保 `ppt/slideMasters/`、`ppt/slideLayouts/` 与 `ppt/theme/` XML 100% 未被篡改。
   - **全对象安全边距重算与零拉伸**：完整迁移源稿全部非标题对象——包括**正文占位符内嵌表格/图表/图片（含 `PlaceholderPicture` `shape_type==14`）**、**组合图形（`MSO_SHAPE_TYPE.GROUP` 递归解包）**、**双栏（`Two Content`）左右文本列**、自由原生表/图表/位图与文本框——按目标 16:9 安全内容带重算坐标（左栏有要点时自动将迁移媒体约束至右栏杜绝重叠）；表格采用 **CJK 加权比例归一化列宽**杜绝第 0 列压扁，图片严格锁定自然长宽比确保 `zero_image_distortion = true`，源页演讲备注无损承接。
   - **标题/页脚零误伤 `fixfit` 与零裁切排版**：引入 `set_shape_rect` 四坐标更新彻底杜绝双行标题上切；修复 `fixfit_pdf_overflow` 误把母版页脚/装饰条判为溢出触发多轮无效重渲及将 `None` 继承字号硬写为 `12pt` 的缺陷，严格排除页眉/页脚安全带与 `idx == 0` 标题占位符，仅对真实出界正文温和微调（下限 `13 pt`）。
   - **独立母版继承与导出一致性审计**：产出 `template-adaptation-audit.json` 与 `template-adaptation-report.md`（逐页记录继承版式、`master_theme_xml_unchanged`、`title_hierarchy_preserved`、`aspect_ratio_adapted`、`zero_image_distortion`、`out_of_bounds_shapes`、`notes_slide_count`、`pdf_page_count_matches`、`pdf_fonts_rendered` 与迁移对象计数），配合 `delivery-hashes.json`、`deck_contact_sheet.png`、`evidence-map.md/.csv` 与 `verify_pptx_deck.py` 形成端到端复核闭环。
3. **适用条件与限制**：依赖 Python 3.9+ 与 `python-pptx`/`Pillow`（缺失时降级纯标准库 OpenXML 写入）；真 PDF/PNG 预览依赖 LibreOffice 环境，缺失时诚实标注。技术文件与母版结构核验仅证明可打开性与版式继承，不替代对科研内容本身的同行评审。

## 好效果
全部验证均在离线合成母版、4:3 源稿与本地盲测靶场（`mock_10_template_adaptation`：将 5 页含过密文字页、4×3 原生表格与原生折线图的 4:3 `source_deck_4x3.pptx` 迁移至 16:9 `target_template_16x9.pptx`，未接触平台隐藏案例）中完成：
- **对比基础 Agent / v3.0 基线**：
  - 彻底修复 `fixfit_pdf_overflow` 误把母版边缘装饰判为溢出触发多轮无效 PDF 重渲并将母版大标题压扁成 `12pt` 的严重缺陷；
  - 彻底修复表格列宽公式第 0 列压扁为 1 EMU 及 `python-pptx` 单独改宽归零标题高度的隐藏缺陷；
  - 新增 `migrate_from_starting` 全对象 4:3→16:9 跨模板迁移引擎（含占位符内嵌媒体、双栏文本、组合图形、原生表格/图表/图片/备注安全重排 + 目标主题 XML 不变性及 PDF 导出字体/页数一致性审计）。
- **确定性检验结果**：全部 **7/7** 项离线回归单元测试（含工作流、v3.0 及 v3.1 新增的 `fixfit` 标题/页脚零误伤、比例列宽防压扁、`set_shape_rect` 防归零、4:3→16:9 原生表/图/位图迁移、以及 `PlaceholderPicture`/`Two Content`/组合图形/图文混排防重叠迁移测试）100% 通过（0 skip）；**6/6** 项 `--strict` 对抗消融探针全部命中；本地盲测靶场以 `warnings=0` 端到端交付 `adapted_16x9_deck.pptx`、`template-adaptation-audit.json`、`deck_contact_sheet.png`、`delivery-hashes.json` 与真 PDF/PNG 预览，逐页目检确认 5 页全部完整继承目标 16:9 母版层次、0 标题塌缩/裁切、0 列宽压扁、0 拉伸失真与 0 越界重叠，`verify_pptx_deck.py` 与 14 门禁 `preflight_skill.py` 均 0 错误 0 警告。
