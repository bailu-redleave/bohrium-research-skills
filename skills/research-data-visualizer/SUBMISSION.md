# 科研数据可视化

## 好任务

让读者能从图形回到原始观测，并避免把不同实验组的时间序列错误连线。

## 好作品

按任务制定图形规格，从表或数据库读取记录。按组排序绘制，显式缺测处断线，均值图保留负值，置信区间注明定义。交付矢量与栅格图、图注及复跑脚本。

从 SKILL.md 的命令开始，调用 scripts/viz_engine.py。先运行 init 读取材料，再按实际任务填写工作区规格，执行第二步并核验输出。Matplotlib，t 区间需要 SciPy。外部透传图须另附完整绘图代码，复杂图不能用简化图替代。

## 好效果

新增重复横坐标、错误分组列、逐对有效样本量、单样本误差和 t 区间测试。

两组各四点，重读 SVG 确认保留两个组标，合计绘制八点。另测试 CSV 与 SQLite 绘图输出。

在本目录执行 `python3 -B -m unittest discover -s tests -v` 和 `python3 -B benchmarks/run_ablation.py` 可复查合成用例和异常处理。上述验证限于本地样例，不代表平台测评分数。

### 让长标签可读

绘图前检查数据源，按字体实测标签占位。优先按词换行，必要时再旋转。检查边界和标签之间的间距。8 组英文长标签在默认布局下挤在一起。修订后自动换行，保留每个样本名和分母。标签超出可用空间时建议拆图。

在本目录运行 `python -B -m unittest discover -s tests -p test_integrity.py -v` 可复核上述关键行为。样例使用合成输入。

## v3.0.0 增量升级说明

- v3.0.0 迭代：支持最多 18 列相关性热图（覆盖 13 维特征集）、双因子分组柱状/箱线图、小提琴图、`line` 阴影 95% CI/SD/SE 误差带、散点 OLS 95% CI 阴影带与 `r/ρ/R²/p` 角注、自动 Kruskal-Wallis/Holm 显著性括号、`figure_data_summary.csv`、`accessibility-audit.json` 与多图拼版 `figure_composite.png`（13/13 单元测试通过）。
