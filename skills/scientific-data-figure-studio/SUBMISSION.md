# SUBMISSION — 科研数据图表生成与保源编辑引擎（`scientific-data-figure-studio` v1.0.0）

## 1. 好任务

科研绘图的真实痛点不是“画不出来”，而是“画得像但不准、导出后改不动、出图后说不清数字来自哪里”：
1. 默认 Matplotlib 导出 SVG 时将文字转曲为 `<path>`，导致投稿返修无法直接改字；
2. 图元高度/点位脱离源数据表，缺少 `element_id ↔ source_file:row:col` 双向溯源；
3. 改旧图时推倒重画，破坏原有图层、ID 与配色；
4. 忽略柱状图 `y=0` 基线、对数轴非正值、未标注单位 ≠ 无量纲、生物实体拼写与中文字体乱码（方框豆腐块）。

本 Skill 面向 `科研数据图表生成与编辑`（`challenge-1bd90d8a`），打通“读源数据—出图/保源改图—期刊样式—双向溯源—六类检查点审计—可编辑矢量与 300 DPI 预览导出”全链路。

## 2. 好作品

- **零依赖确定性底座 + 可选 Matplotlib 出版级渲染**：[scripts/chart_engine.py](scripts/chart_engine.py) 仅需 Python 3.9+ 标准库即可完成数据画像、XML 保源编辑、W3C 分层可编辑 SVG 生成（每根柱/每个点嵌入 `data-source-file`/`data-source-row`/`data-value` 属性）与六类审计；检测到 Matplotlib 时强制 `svg.fonttype='none'` 与 `pdf.fonttype=42`，同步导出 `.svg` + `.pdf` + `300 DPI .png` + 自动检测中文字体 + Okabe-Ito 色盲友好配色与 Nature/Science/Cell/IEEE 样式预设。
- **2+1 极简闭环**：`init`（数据画像 + 现有 SVG 体检 + 字体探测 + 早期 `partial` 检查点）→ 可选 `edit-svg`（外科手术式 XML 保源编辑 + 元素级 `change-log.json`）→ `build`（渲染 + `element-provenance.csv` 双向溯源 + 六类检查点审计 + `output_contract` 严格封装）。
- **明确边界**：专注数据到图元的准确映射、期刊样式、保源编辑与交付校验；不替代统计检验方法选择，不凭空编造缺失数据或未安装渲染器的二进制预览。

## 3. 好效果

内置离线可复跑同输入消融基准 [benchmarks/run_ablation.py](benchmarks/run_ablation.py)（合成样本，非正式评测案例），量化验证 5 项核心痛点改进：
- **可编辑 SVG 文字保真**：拦截 0 `<text>` 节点的转曲 SVG（`cp5_editable_source.pass = False`），本引擎产出 SVG 保留全部真实 `<text>` 节点与 `data-source-*` 属性；
- **双向源数据映射精度**：所有图元自动回溯到 `source_file : row_index : col : source_literal`，`max_abs_diff = 0.0`；
- **保源 SVG 外科编辑**：仅修改目标 `<text>`/`<rect>`，100% 保留未改动图层 `<g>`、`<defs>` 与元素 ID，并输出逐项 `before/after` 变更日志；
- **视觉失真与单位拦截**：自动拦截截断基线柱状图（`y_zero_baseline: false`）、对数轴非正值、缺失科学实体拼写与未标注单位误标 `dimensionless`；
- **严格契约与无依赖降级**：即使强制 `--stdlib-svg` 纯标准库模式仍稳定产出合法可编辑 SVG 与合规 `result.json`。
