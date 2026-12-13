# 科研数据可视化领域规则与高级选项（v2.0）

## 1. 图表类型与统计编码细则
- **`bar_with_error`**：支持 `error_bar_definition` 取 `sd` / `se` / `ci95`（精确双侧 $t$ 临界值，无 SciPy 时自动使用标准库精确表与 Cornish-Fisher 近似）/ `iqr`（以中位数为中心，上下四分位数按线性插值）/ `none`；任一组 `n=1` 禁止估计误差区间；设 `show_points: true` 叠加黄金分割抖动观测点；负值自动保留 `y=0` 基准线。
- **`box`**：支持 `group_order` 指定分组顺序与 `show_points: true` 叠加原始个体观测点；长分类标签按真实渲染字形自动尝试不旋转 → 词换行 → 30°/55°/90° 旋转并验证不越界、不重叠。
- **`line`**：按 `x_col` 排序，使用 `group_col` 区分不同序列；同组出现重复 `x` 时先核实是否为不同对象轨迹，确需聚合时才显式设 `replicates: "mean"` 或 `"median"`；缺失 `y` 保持断线，绝不跨缺失硬连线。
- **`scatter`**：支持 `group_col` 差异颜色与标记编码，可选 `show_trendline: true` 叠加分组 OLS 拟合线并记录斜率与 $R^2$。
- **`heatmap_corr`**：用 `columns` 声明 2–10 个数值字段（排除 ID 列），采用 `cividis` 色盲友好配色，逐对计算完整观测 Pearson $r$ 并逐格标注 `r` 与有效配对数 `n=`（`<3` 对或零方差显示 `NA`）。
- **`histogram`**：单变量分布直方图（多组请拆分子图）。

## 2. 数据完整性与复跑核验
- 多表 SQLite 必须显式传 `table_name`；CSV 重名列、空表头或行宽错位会自动拦停核查。
- 复跑命令：`python3 /app/output/plot_repro.py /input /app/work/recheck`（末项须为全新目录，自动核验输入 SHA-256 与渲染输出）。
