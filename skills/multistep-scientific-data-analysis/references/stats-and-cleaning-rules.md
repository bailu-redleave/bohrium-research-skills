# 多步骤科研数据分析 — 清洗、联表、容错与统计口径细则（v3.1.1）

## 1. 安全硬边界 vs 单步非阻断容错（v3.1.0 核心）
- **仅保留 3 处只读/路径安全硬拦截**：`primary_source.sql` 与 `sql_queries[].sql` 中的写库语句（`DROP`/`DELETE`/`UPDATE`/`INSERT`/`ALTER`/`CREATE`/`ATTACH`/`PRAGMA =`），以及 `left_join` / `source_file` 的路径穿越（`..` 或越出 `/input/`）。
- **其余非安全边缘异常一律单步 soft-skip（`status: "partial_warning"`）并写入 `warnings[]`**：包括列名微差/大小写不一致（自动模糊匹配 Exact → Casefold → 规范化 → `difflib >= 0.78`）、空分组/样本不足、常量列、奇异回归设计矩阵、联表键缺失或未授权失配、只读 SQL 查询引用不存在表等，绝不因单步异常中断后续分析、图表、报告回填与 `result.json` 落盘。

## 2. 联表（`left_join`）与样本核对
```json
{"op":"left_join","file":"labs.csv","on":["id","visit"],"columns":["age"],"validate":"many_to_one","allow_unmatched":false}
```
- 默认 `many_to_one`，双侧唯一时填 `one_to_one`；遇到右表空键、重复键、覆盖已有字段或未授权失配时记录 `partial_warning` 并保留左表继续下游分析；确认允许失配时显式设 `allow_unmatched: true`。
- 关联前后左表行数不变；按去首尾空白字符串匹配并保留前导零；多对多关系须先按独立研究单位聚合再关联。
- `drop_key_duplicates` 必须声明完整键；残缺键记录分别保留，同键内容冲突须核查后再决定是否设 `keep: "first"`。
- `source_parity.row_multiset_match` 通过同名列逐行字符串哈希比对整表（保重数、忽略行列顺序）；`init` 阶段会对 SQLite 表执行实测 `SELECT COUNT(*)` 核验后再预填相对路径只读 `sql_queries`（兼容 `file` / `db` 字段）。

## 3. 多表分析、检验设定与精确算法说明
```json
{"id":"A1","type":"group_compare","source_file":"iris.csv","group_col":"species","value_col":"petal_length","group_order":["setosa","versicolor"],"primary_test":"welch_t"}
```
- **多 CSV 独立数据源**：每个分析项均可通过可选 `source_file` 指定 `/input/` 内任意辅助 CSV/TSV 表（并自动纳入 `replay-inputs.json` 哈希校验）。
- **方向**：两组均差与秩效应均按 `group_order[0] - group_order[1]`（未指定按字典序）。均差置信区间不可解释为秩效应区间。
- **精确 Mann-Whitney U**：合并样本量 $N \le 64$ 时使用整数双倍秩和动态规划（保留并列分配次数与双侧绝对偏差定义）；更大样本采用并列校正正态近似。
- **精确 Fisher 与 Spearman**：2×2 列联表最小期望频数 `< 5` 时自动采用双侧 Fisher 精确检验（保留 Pearson 对比）；`correlation` 设 `primary_test: "spearman"` 且完整配对 $\le 8$ 时采用绝对相关系数排列精确 $p$ 值。
- **回归诊断与验证边界**：`ols_regression` 除系数 SE/$t$/$p$/95% CI/标准化 $\beta$/VIF/Durbin-Watson/确定性 5 折 CV 外，同时报告 **Koenker Breusch-Pagan 异方差检验**与**残差 Shapiro-Wilk 正态性检验**；完美拟合或奇异矩阵时不报伪系数检验；默认交错 5 折 CV 仅适合独立样本，时间序列或受试者分组数据须在报告局限中注明。
- **图表与总览**：纯标准库生成可编辑 SVG，有 Matplotlib 时补出 300 DPI PNG/PDF 并汇总为 `summary_figure.png`（自动配置可用中文字体与 `axes.unicode_minus=False`）。
- **微量值精度**：小数值与极小 $p$ 值在报告中保留有效科学计数，不静默截断为 `0.0000`。

## 4. 常用回填占位符
`{{n_rows_raw}}`、`{{n_rows_clean}}`、`{{n_rows_removed}}`、`{{n_outliers_flagged}}`、`{{SQL1.total_rows}}`、`{{parity.pairs_checked}}`、`{{A1.<col>.mean:.4g}}`、`{{A2.p_primary:.4g}}`、`{{A2.p_adj_holm:.4g}}`、`{{A2.eta_squared:.4f}}`、`{{A3.max_abs_r:.4f}}`、`{{A4.r2:.4f}}`、`{{A4.cv5_r2:.4f}}`、`{{A4.bp_p_value:.4g}}`、`{{A2.group.<name>.mean:.3f}}`。
