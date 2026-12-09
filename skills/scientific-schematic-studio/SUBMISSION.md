# SUBMISSION — 科研示意图生成、无损编辑与溯源引擎（`scientific-schematic-studio` v4.0.0）

## 1. 好任务

论文、答辩稿与基金本子中的机制图、生物通路图、实验流程图和结构关系图，需要“**科学上准确、结构上可编辑、导出上可投稿**”。通用基础 Agent 在科研示意图任务中高频出现五类致命硬伤：
1. **实体与极性画错**：把抑制（`-|`）画成激活（`->`）、上下游颠倒、包含关系画成并列，或凭记忆添加材料中不存在的基因名/浓度/时间点；
2. **图例与图面脱节**：图例项、配色或线型与实际绘制的实体/关系对不上，修改数据后无法同步重绘；
3. **只有位图不可编辑**：文字转曲或仅输出栅格 PNG，无分层 `<g id>`，改一个标签就要整张重画；修改已有 SVG 时丢弃原图层或污染 `ns0:` 命名空间；
4. **渲染兼容与排版翻车**：SVG `<marker>` 在部分 PDF/预览渲染器中丢失 T 型抑制端；中英文混排溢出方框、平行双向边重叠、标签遮挡节点；
5. **缺少出版导出校验**：未检查 300 DPI 分辨率、最小字号/线宽、红绿配色色盲冲突或空白渲染图。

本 Skill 针对 `科研示意图生成与编辑`（`challenge-98e5a474`），提供“材料溯源 → 分层可编辑 SVG / 无损编辑 / 源数据图 → PDF/PNG 导出与合规审计”的一体化离线引擎。

## 2. 好作品

- **三合一确定性引擎**：[scripts/schematic_engine.py](scripts/schematic_engine.py) 与 [scripts/core_guardrails.py](scripts/core_guardrails.py) 的 SVG 生成与编辑核心仅依赖 Python 3.9+ 标准库（首行 `sys.dont_write_bytecode = True` 兼容只读 `/skills/weekly-skill`）：
  - **`schematic` 模式**：输出 8 层标准 `<g id="layer-*">` 可编辑 SVG（100% 真实可选 `<text>`），覆盖 6 种节点形状与 7 类语义关系，**全部箭头与 T 型抑制端使用切向内联矢量几何绘制（零 `<marker>` 跨渲染器丢失风险）**；内置 CJK+Latin 宽度估算自动换行、斜体基因/物种术语标注（`italic_terms`）、`row_flow`/`top_down`/`compartment_grid`/`explicit` 四种布局、平行双向边与障碍绕行二次贝塞尔曲线、Okabe-Ito 色盲友好配色及**自动双向同步图例**；
  - **`svg_edit` 模式**：标准注册 SVG/XLink 命名空间（零 `ns0:` 污染），提供 10 种非破坏性定向编辑操作并输出前后元素/图层保留差分；
  - **`passthrough_svg` 与 `chart` 模式**：复杂多面板生物机制图或定制 Matplotlib 组合图可通过 `mode: "passthrough_svg"` 接入统一 300-DPI PNG（写实 `pHYs` DPI 元数据）+ PDF 导出、实体拼写核查、极性反转与溯源审计；内置 `chart` 模式覆盖 `bar/grouped_bar/horizontal_bar/line/scatter/box/heatmap`、对数轴、`y_zero_baseline` 与期刊尺寸预设（`nature_single/nature_double/science/cell/ieee`）。
- **真渲染导出与 10 项审计**：自动级联 `cairosvg` / `rsvg-convert` / `inkscape` / `resvg` / `pymupdf` 导出矢量 `.pdf` 与 300-DPI `.png` 并核查墨水率；内置 **5 级原文短引溯源、激活↔抑制极性反转拦截、数值单位漂移拦截**、AABB 节点/边标签重叠与裁切检测、红绿配色警告及一键重绘脚本 `reproduce.py`。
- **适用边界**：适用于关系/机制/通路/流程/层级示意图新建、已有 SVG 局部无损修改与配套源数据图；不适用于艺术插画、海报封面或纯统计推断。

## 3. 好效果

内置离线可复跑合成消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（基于合成对照样本，非官方正式评测案例），在 **6 类**高发失败模式上实测验证（**6/6 PASS**）：
- **激活↔抑制极性反转拦截**：准确检出 `relation="activate"` 配抑制引文与 `relation="inhibit"` 配激活引文，且对正确极性零误报；
- **单位漂移拦截**：检出图面标签 `10 mM` 与来源引文 `10 uM` 的量级错配；
- **分层可编辑 SVG + 内联几何 T 型抑制端 + 图例同步**：多区室生物通路图（含双向反馈与跨层绕行边）生成真实可选 `<text>`、标准 `layer-*` 图层、0 节点重叠、0 画布裁切；
- **已有 SVG 保图层无损编辑**：定向改字/改色/缩柱高后 100% 保留未改图层与 ID，且零 `ns0:` 前缀污染；
- **色盲红绿配色预警**：准确识别原始纯红+纯绿组合，默认 Okabe-Ito 配色零预警；
- **真实 PDF + 300-DPI PNG 导出与非空白校验**：端到端生成合法 `%PDF-` 矢量文件与非空白高分辨率 PNG，并附可复跑 `reproduce.py`。

完整回归测试见 [tests/test_workflow.py](tests/test_workflow.py)。
