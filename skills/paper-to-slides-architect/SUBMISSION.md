# 论文转学术 PPT 引擎（`paper-to-slides-architect` v3.1.0）

## 好任务
将长篇学术论文（PDF/Markdown/DOCX）、定量数据表（CSV/TSV）与实验原图转化为面向指定听众、页数和汇报时长的可编辑学术 PPT，是科研组会、国际会议与答辩中的最高频刚需。通用 Agent 在该任务上普遍存在五大痛点：直接粘论文长段落形成文字墙、捏造或串写实验数值与复合单位、忽略给定母版色板与占位符层次、讲稿照念页面要点缺乏过渡与时长控制、以及在边缘格式告警上反复卡死导致整稿交付失败。本题致力于在真实母版约束下打通「主线重构 → 循证绑定 → 视觉零溢出渲染 → 独立验真」的端到端确定性流水线。

## 好作品
本 Skill 采用 `init → build + verify` 两命令闭环（入口 [SKILL.md](SKILL.md)，完整字段与规则见 [references/domain-rules.md](references/domain-rules.md)），核心流程与设计要点如下：
1. **全量盘点与工单自动预填（`init`）**：解析 `/input/` 下论文、CSV/TSV、原图与 `.pptx` 母版/版式，置顶无截断展示 `case.json` 与工单元数据，显式识别加密 PDF（`pdf_encrypted_password_required`）与纯扫描无文本层 PDF（`pdf_scanned_no_text_layer`），自动扫描 PDF 嵌入图坐标与邻近图注并输出可直接调用的 `pdf_crop` 候选，自动预填听众、时长、目标页数、母版路径及契约 `.pptx` 文件名，产出 `corpus-digest.md`、`pptx-inventory.json` 与早期 `partial` 检查点。
2. **循证排版与高信噪比视觉组件（`build`）**：
   - **100% 非阻断交付架构**：默认运行模式下将非致命密度/措辞/锚点提示全部降级为 `validation.json["warnings"]`，只要 `slides[]` 非空即完整构建 `.pptx`、PDF/PNG 预览、`deck_contact_sheet.png`、`evidence-map.md/.csv`、`speaker-notes.md` 与 `delivery-hashes.json`；保留 `--strict` 硬门禁供自动化回归测试。
   - **视觉与数据组件**：支持顶部 KPI 指标卡片条（`kpi_cards`，按卡片宽度与 CJK 字符宽度自适应字号）、左图右结论/左要点右图表双栏切换（`media_side`）、内联 Markdown `**加粗**` 自动转原生 OOXML 粗体 run（零裸露 `**`）、读取母版主题色且采用 CJK 加权比例归一化列宽的原生可编辑对比表格（杜绝第 0 列压扁）、自动继承主题色板且带数据标签的原生 CSV 图表、等比锁死的论文原图/PDF 裁片（支持 SVG 栅格化兜底），以及自动避让页脚的页底来源脚注。
   - **科学证据与控时护栏**：支持 `±` 误差区间共享单位解析（如 `88.4 ± 0.8%`）与 Markdown/CSV 表格表头列单位精确绑定（绝不放宽跨单位错配校验）、物理页/节/行锚定与不等号方向校验、`usable_seconds = duration*60 - 60` 与口语语速双口径控时、讲稿去复读 Jaccard 提醒、`omitted_items` 与敌对 `backup_qa`。
   - **安全 `fixfit` 与零裁切排版**：引入 `set_shape_rect` 四坐标完整更新（彻底杜绝 `python-pptx` 单独改宽度导致占位符高度归零 `cy="0"` 引起的双行标题上切）、自适应母版字号（能放下保持 `None` 纯母版继承，窄栏溢出时平滑缩调保底 `>= 13.5 pt`），配合 `pdftoppm`/`PyMuPDF` 双后端 PNG 渲染与标题/页脚零误伤 `fixfit`（下限 `13 pt`）。
3. **适用条件与限制**：依赖 Python 3.9+ 与 `python-pptx` / `Pillow`（缺失时优雅降级至纯标准库 OpenXML 写入）；真 PDF/PNG 渲染依赖容器安装 LibreOffice，缺失时诚实记录状态而不伪造。技术文件检查仅核验可打开性与来源溯源，不替代同行评审对科学质量的判断。

## 好效果
全部验证均在离线合成论文、CSV、母版模板及本地盲测靶场（`mock_08_paper_to_slides` 8 页 10 分钟电化学会议汇报，未接触平台隐藏案例）中完成：
- **对比基础 Agent / 旧版基线**：修复非致命软校验阻断 `.pptx` 构建、修复多列窄表第 0 列压扁为 1 EMU、修复 `±` 误差区间单位误报与 `fixfit` 误伤母版标题/页脚；新增顶部 KPI 指标条、左图右结论双栏排版与 PyMuPDF PNG 预览兜底。
- **确定性检验结果**：全部 **28/28** 项离线单元测试（含 22 项回归及 v3.1 新增的非阻断交付、表格比例列宽、标题/页脚保护 `fixfit`、`set_shape_rect` 防标题归零、表格列头单位绑定、Markdown 粗体转原生 run、PDF 嵌入图自动发现与加密 PDF 隔离测试）100% 通过（0 skip）；**8/8** 项 `--strict` 对抗消融探针全数命中；本地 8 页盲测以 `warnings=0` 完整输出 `conference_talk.pptx`、PDF/PNG 预览、`deck_contact_sheet.png`、`evidence-map.md/.csv` 与 `delivery-hashes.json`，逐页目检确认 0 标题塌缩/裁切、0 列宽压扁、0 元素重叠，且 `verify_pptx_deck.py` 与 14 门禁 `preflight_skill.py` 均 0 错误 0 警告。
