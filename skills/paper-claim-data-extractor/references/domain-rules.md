# 文献结论与数据提取规范（Domain Rules）

## 1. 目标字段四级状态与“未报告非零”铁律
- `reported`：原文明确报告；必须包含原样 `scalar`、`units`、`experimental_condition`、精确 `paragraph_id`/`location` 与 5 级核验通过的 `quote`。
- `not_reported`：全文（含表格与图注）未报告；`scalar` 必须为 `null`，严禁填 `0`、`N/A` 数值占位或推测值。
- `source_conflict`：论文内部多处（如摘要 vs 表格）报告相互矛盾的数值或条件；必须在 `conflict_detail` 完整记录冲突双方定位与原值。
- `extraction_failed`：源文件损坏、扫描件无文本层或加密导致无法读取；`scalar` 必须为 `null` 并记入 `exceptions[]`。

## 2. 认知分层（`claim_type`）
- `measured_data`：直接实测指标、表内数据与统计检验量。
- `explicit_conclusion`：作者基于本文实验明确得出的主结论（不含推测限定词）。
- `limitation`：作者明确声明的适用边界或实验局限。
- `speculative`：含 `may`/`might`/`suggests`/`可能`/`提示` 等推断或假设性表述。
