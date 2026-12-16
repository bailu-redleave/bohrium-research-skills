# 本地修订说明

## 重复存储、效应区间与分母

每项可指定 compare_snapshot（source_rel、table_name、ignore_columns、numeric_columns）逐行核对第二份存储，保留重复次数。先查 explicit_snapshot_checks，再结合原始报告判断是否可合并。sensitivity_iqr 为 true 时列出按组保留数。两独立组报告分组重采样的 Hedges g 区间，任一组不足 5 例则说明原因。逐对 Welch 区间未校正，多重性调整仅用于相应 p 值。

## 3.4.0

声明 `compare_snapshot` 时，记录数相同仍须逐值、逐重复次数核对。若状态不是 `match`，保留报告并标记 `partial`。严格构建和独立验收都要求先消除差异。

打乱记录后比较分组区间。把第二份数据的一个读数改动 0.25，检查 `validation.json` 中的 `unconfirmed_snapshots`，再核对左右各一条差异。

## 3.4.1

副本初筛按列名对齐，区分高精度读数、含前导零的标识符、空串和数据库空值。重复记录按出现次数核对。
