# SUBMISSION — `bio-pathway-diagram-studio` (`v1.0.0`)

## 好任务（Problem Worth Solving）

绘制生物机制图与信号通路图时，通用 Agent 常犯五类科学错误：不区分激活箭头与抑制 T 型钝端导致调控极性反转；将基因名、蛋白名、复合物与亚细胞区室（胞外/细胞膜/胞质/细胞核/线粒体）混排错位；图例与图面颜色/线型脱节；仅输出不可编辑位图或粗暴重画破坏已有 SVG 图层结构；以及缺乏从原始生物文献与数据表到图中节点/边的逐条溯源。

## 好作品（Architecture & Usage）

`bio-pathway-diagram-studio` 基于零外部依赖 Python 3.9+ 分层矢量引擎（`scripts/schematic_engine.py`），支持新建生物通路机制图（`schematic`）、保图层无损 SVG 编辑（`svg_edit`）、复杂多面板透传（`passthrough_svg`）及真实源数据图表（`chart`）：

1. **`init`**：全量盘点 `/input/` 原始生物文献、数据表与已有 `.svg` 图层结构，探测本地 PDF/PNG 渲染后端（`cairosvg` / `rsvg-convert` / `inkscape` / `resvg` / `pymupdf` 级联），生成 `case-brief.md`、`svg-inventory.json`、`schematic-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：输出分层可编辑 SVG（真实可选 `<text>` + 内联几何箭头/T 型抑制端/磷酸化/泛素化/转运/结合/切割样式，零 `<marker>` 兼容性丢失）+ 矢量 PDF + 300-DPI PNG；自动执行激活/抑制极性反转拦截、5 级无损原文溯源、图例-图面双向同步、AABB 节点/标签重叠与画布裁切检测、Okabe-Ito 色盲友好配色与红绿冲突预警、PNG 墨水非空白校验、已有 SVG 保留差分以及可一键重绘的 `reproduce.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`）与确定性对抗消融套件（`benchmarks/run_ablation.py`，覆盖激活/抑制极性反转拦截、无损 SVG 命名空间与图层保留、数值/单位漂移拦截、红绿配色预警与 AABB 重叠裁切检测），所有本地演示案例均明确标为合成夹具。
