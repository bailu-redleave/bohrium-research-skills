# SUBMISSION — `research-data-visualizer` (`v1.0.0`)

## 好任务（Problem Worth Solving）

科研数据可视化中，通用 Agent 常犯五类典型错误：只给“建议画柱状图”的文字而不产出真实图件；不核对真实 CSV/SQLite 表行数（甚至残留 3 行占位数据）导致样本量口径失真；截断柱状图基线、漏写误差线定义或使用色盲不可辨配色；图注缺少单位、样本量与统计方法；以及将旧论文案例/旧基线错误套用到新版归属数据集上。

## 好作品（Architecture & Usage）

`research-data-visualizer` 提供零外部依赖 Python 3.9+ 核心（原生支持 CSV/TSV 与只读 SQLite3 数据库剖析 + 纯标准库 SVG 兜底）并自动调用 Matplotlib 输出发表级矢量/位图引擎（`scripts/viz_engine.py`）：

1. **`init`**：全量剖析 `/input/` CSV/TSV 与 SQLite `.db`/`.sqlite` 数据表，精确计算真实行数、重复行、缺失率、数值分布与分类水平，输出 `data-profile.json`、32 KB `corpus-digest.md`、预填 `viz-spec.starter.json` 与诚实 `partial` 检查点。
2. **`build`**：直接从真实数据表渲染可编辑 `.svg`（`svg.fonttype='none'`）、矢量 `.pdf`（`pdf.fonttype=42`）与 300-DPI `.png`，同步校验 `reported_n` 与源表行数一致、柱状图零基线（禁止截断基线）、误差线口径（`sd`/`se`/`ci95`/`iqr`/`none`）、Okabe-Ito 色盲友好配色与差异化点形、独立发表级图注（`figure-captions.md`）、防旧基线错标/伪造批准过宣称门禁、可复现脚本 `plot_repro.py` 以及独立核验脚本 `verify_data_viz.py`。

## 好效果（Verification & Ablation Evidence）

通过端到端单元测试（`tests/test_workflow.py`，含真实 CSV 与动态构建 SQLite 数据库双源测试及 `verify_data_viz.py` 独立核验）及 6 组确定性对抗消融探针（`benchmarks/run_ablation.py`：申报样本量与真实表行数不符拦截、柱状图截断基线拦截、非法误差线定义拦截、关闭色盲友好配色拦截、缺失图注/坐标轴标注拦截、未否定旧基线错标或伪造批准过宣称拦截），本地演示均为合成夹具。
