# SUBMISSION — `graphical-abstract-studio` (`v1.0.0`)

## 好任务（Problem Worth Solving）

制作科研论文图文摘要（Graphical Abstract）时，通用 Agent 常把大段文字硬塞进画布导致视觉拥挤不可读、丢失或改写核心定量数值与单位、颠倒激活与抑制极性、只输出无法再编辑的位图或重画已有 SVG 破坏原图层结构，且缺乏可复核的原文依据。

## 好作品（Architecture & Usage）

`graphical-abstract-studio` 提供零外部依赖 Python 3.9+ 分层矢量图文摘要与保图层无损编辑引擎（`scripts/schematic_engine.py`），全面支持 `graphical_abstract` 三栏叙事结构（问题/输入 → 核心机制/方法 → 定量结果）、`figure03` 原生物文献机制图、真实源数据图表与已有 SVG 无损编辑，同步导出分层可编辑 SVG + 矢量 PDF + 300-DPI PNG，并内置极性反转拦截、单位漂移检查、图例双向同步、Okabe-Ito 色盲友好配色与 AABB 重叠裁切审计。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`）与确定性对抗消融套件（`benchmarks/run_ablation.py`，覆盖极性反转、单位漂移、SVG 无损图层保留、红绿配色预警与 AABB 重叠裁切检测），所有本地演示均明确标为合成夹具。
