# 科研数据清洗外置规则配置细则（v2.0）

## 1. 长表分指标单位、日期格式与按列哨兵码示例
```json
{
  "primary_key_columns": ["id", "visit"],
  "dedup_policy": {"enabled": true, "normalize_key": false, "keep": "review"},
  "column_rules": [
    {"column": "sample_code", "role": "identifier"},
    {"column": "when", "role": "date", "date_formats": ["%d/%m/%Y", "%Y-%m-%d"]},
    {"column": "value", "role": "numeric_metric", "use_default_sentinels": false, "sentinel_values": ["-999", "NA"]}
  ],
  "per_metric_rules": [
    {"metric_column": "metric", "metric_match": "power", "value_column": "value", "unit_column": "unit", "target_unit": "W", "unit_conversions": {"mW": "0.001", "MW": "1000000"}, "physical_min": 0},
    {"metric_column": "metric", "metric_match": "temperature", "value_column": "value", "unit_column": "unit", "target_unit": "K", "unit_conversions": {"°C": {"factor": "1", "offset": "273.15"}}}
  ]
}
```

## 2. 关键边界规则
- **分列与单列不重复换算**：数值与单位分列使用 `per_metric_rules` 时，禁止再对该数值列叠加单列 `unit_conversions`；指标名与单位均区分大小写（`μ` 与 `µ` 等价），用字符串传精确十进制系数，换算公式为 `val * factor + offset`，先换算再判 `physical_min`/`physical_max`。
- **日期校验**：未指定 `date_formats` 时接受 `2024-01-05`、`2024/1/5`、`2024年1月5日`、`05-Jan-2024`；显式给定 `date_formats` 时仅接受指定格式；歧义日期、无效闰日或溢出值保留原文并标 QC。
- **主键与冲突**：复合主键缺任一分量标 `incomplete_key` 并保留；同键内容不一致标 `key_conflict` 并保留；仅工单允许时启用 `normalize_key: true`（保留希腊字母、重音与符号）或 `keep: "first"|"last"|"most_complete"`。
- **复跑核验**：`python3 /app/output/reproduce_clean.py --input-dir /input` 在临时目录重做清洗并逐行复核报告、单位映射表与审计日志。
