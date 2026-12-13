# 多步骤科研数据分析 — 清洗、联表与统计口径细则（v2.3）

## 1. 联表（`left_join`）与样本核对
```json
{"op":"left_join","file":"labs.csv","on":["id","visit"],"columns":["age"],"validate":"many_to_one","allow_unmatched":false}
```
- 默认 `many_to_one`，双侧唯一时填 `one_to_one`；右表空键、重复键、覆盖已有字段或左表未授权失配均主动终止。确认允许失配时显式设 `allow_unmatched: true`。
- 关联前后左表行数不变；按去首尾空白字符串匹配并保留前导零；多对多关系须先按独立研究单位聚合再关联。
- `drop_key_duplicates` 必须声明完整键；残缺键记录分别保留，同键内容冲突须核查后再决定是否设 `keep: "first"`。
- `source_parity.row_multiset_match` 通过同名列逐行字符串哈希比对整表（保重数、忽略行列顺序）；为 `false` 时排查精度/编码/空值差异。

## 2. 检验设定与精确算法说明
```json
{"id":"A1","type":"group_compare","group_col":"arm","value_col":"response","group_order":["treated","control"],"primary_test":"welch_t"}
```
- **方向**：两组均差与秩效应均按 `group_order[0] - group_order[1]`（未指定按字典序）。均差置信区间不可解释为秩效应区间。
- **精确 Mann-Whitney U**：合并样本量 $N \le 64$ 时使用整数双倍秩和动态规划（保留并列分配次数与双侧绝对偏差定义）；更大样本采用并列校正正态近似。
- **精确 Fisher 与 Spearman**：2×2 列联表最小期望频数 `< 5` 时自动采用双侧 Fisher 精确检验（保留 Pearson 对比）；`correlation` 设 `primary_test: "spearman"` 且完整配对 $\le 8$ 时采用绝对相关系数排列精确 $p$ 值。
- **回归与验证边界**：完美拟合无可估计残差方差时不报系数 $t/p$ 检验；默认交错 5 折 CV 仅适合独立样本，时间序列或受试者分组数据须在报告局限中注明。
- **微量值精度**：小数值与极小 $p$ 值在报告中保留有效科学计数，不静默截断为 `0.0000`。

## 3. 常用回填占位符
`{{n_rows_raw}}`、`{{n_rows_clean}}`、`{{A1.p_primary}}`、`{{A1.p_adj_holm}}`、`{{A1.eta_squared:.4f}}`、`{{A2.r2:.4f}}`、`{{A2.cv5_r2:.4f}}`、`{{A1.group.<name>.mean:.3f}}`。
