# SUBMISSION — `exp-workflow-diagram-studio` (`v1.0.0`)

## 好任务（Problem Worth Solving）

绘制实验装置图与科研技术路线流程图时，通用 Agent 常将样品流、检测信号与反馈控制混为同一种箭头、遗漏或改写关键实验参数与单位、不区分装置分区与工序层级、仅输出不可编辑位图或重画已有 SVG 破坏原图层，以及缺少逐元件的原始材料溯源。

## 好作品（Architecture & Usage）

`exp-workflow-diagram-studio` 提供零外部依赖 Python 3.9+ 分层矢量图与保图层无损编辑引擎（`scripts/schematic_engine.py`），全面覆盖 `apparatus_and_technical_route`、`figure03` 原文献机制图与真实源数据图表：支持 `sample_flow` / `signal_readout` / `control_loop` / `data_output` / `activate` / `inhibit` 内联几何箭头、分区网格与流式布局、已有 SVG 无损保留编辑、真实 PDF 与 300-DPI PNG 导出、图例双向同步、AABB 重叠裁切与单位漂移审计以及可复现 `reproduce.py`。

## 好效果（Verification & Ablation Evidence）

通过完整端到端单元测试（`tests/test_workflow.py`）与确定性对抗消融探针（`benchmarks/run_ablation.py`，覆盖极性反转、单位漂移、SVG 无损图层保留、红绿配色预警与 AABB 重叠裁切检测），所有本地演示均明确标为合成夹具。
