# 科研数据可视化（v2.1）

## 好任务

科研数据可视化远非“画一张好看的图”，而是从原始数据表/SQLite 到可投稿发表级图件的严谨证据链：若选型失误（如无序分类用饼图）、截断柱状图基线、误差线不写定义、配色在灰度/色觉障碍下不可区分、缺少统计标注与独立图注、或换机无法重跑，图表即使美观也会误导科学结论。本 Skill 聚焦“数据画像与图型推荐 → 诚实视觉编码与统计标注 → 期刊栏宽可编辑矢量导出与灰度/色盲可辨核验 → 一键确定性复跑”的全链路工程化，不越界替代实验设计与论文润色。

## 好作品

入口 [SKILL.md](SKILL.md) 配合零外部核心依赖的 `scripts/viz_engine.py` 实现两步闭环（详尽参数见 [references/domain-rules.md](references/domain-rules.md)）：
1. **只读画像与图型推荐（`init`）**：解析 `/input/` 全部 CSV/TSV 与只读 SQLite 数据库，记录精确行数、重复行、缺失值与列统计，自动输出基于数据结构与量纲跨度的图型推荐与否决理由，并落盘 `partial` 检查点。
2. **出版级渲染、统计标注与无障碍审计（`build`）**：
   - 支持 `scatter`（自动 OLS 趋势线 + Pearson `r` / Spearman `ρ` / `R²`）、`box`（个体点叠加 `show_points` + 自定义分组序）、`bar_with_error`（强制 `y=0` 基线 + `sd`/`se`/`ci95`/`iqr` + 可选灰度纹理 `grayscale_hatch`）、`line`（显式缺测断线 + 重复 x 口径校验）、`histogram`、`heatmap_corr`（`cividis` 感知均匀色图 + 逐对有效 `n`）及 `composite` 多面板 `(a)/(b)/(c)` 联图；
   - 纯标准库 Welch t 检验 + Holm-Bonferroni 校正自动绘制显著性括号（`annotate_stats: true`）并自动写入 `figure-captions.md`；
   - 支持 `nature_single`/`nature_double`/`ieee_double` 等期刊栏宽预设、`log_x`/`log_y` 对数轴、自动字形测宽换行/旋转防重叠，并生成 BT.709 灰度与红绿色盲（Viénot）三联视觉审核图 `*_accessibility.png`；
   - 锁定 `svg.fonttype='none'` 与 `pdf.fonttype=42`，同步导出 `.svg` + `.pdf` + 300-DPI `.png`、`plot_repro.py`、`viz-summary-stats.csv`、`data-provenance-audit.json` 与 `verify_data_viz.py`。

## 好效果

全部测试均基于本机合成数据与对抗夹具离线完成（未接触平台隐藏素材，不编造线上分数）：
- **单元测试**：通过 `tests/` 全部回归、压力、完整性与 `v2.1` 专项测试（涵盖重复横坐标、单样本误差拦截、纯标准库 `t` 临界值与 Welch/Holm 显著性括号、OLS+Spearman 趋势标注、期刊栏宽预设、灰度/色盲三联审计图、多面板 `(a)/(b)` 联图、长标签自动换行与 SQLite 只读出图），0 失败、0 跳过。
- **消融对抗**：通过 `benchmarks/run_ablation.py` 全部 6 项反作弊探针（截断基线拦截、非色盲安全拦截、空图注拦截、行数造假拦截、越界声明拦截、复跑校验），且 `plot_repro.py` 可离线逐字节复现 PNG 输出。
- **边界与限制**：完整矢量/300-DPI 渲染依赖 Matplotlib（可选 Pillow 生成三联无障碍预览图），无 CJK 字体时中文图注/标签会显式报错而不静默缺字；自动显著性标注仅覆盖成对均值比较（Welch + Holm），非参数或复杂混合效应模型需结合统计引擎补充说明。
