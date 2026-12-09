# PRISMA 系统性文献综述规范（Domain Rules）

## 1. PRISMA 两轮筛选计数守恒方程
- `screened_stage1 = identified - duplicates_removed`
- `assessed_stage2 = screened_stage1 - excluded_stage1`
- `included_final = assessed_stage2 - excluded_stage2`
- 每条排除记录必须标注最终结局（`excluded_duplicate` / `excluded_stage1_title_abstract` / `excluded_stage2_fulltext` / `excluded_no_fulltext`）并绑定已定义的 `exclusion_clause_id` 与逐条理由。

## 2. 纳入研究多维质量评价量表
每篇 `included_final` 文献至少评估 3 个显式维度（如 `design_validity`、`bias_risk`、`measurement_rigor`、`reporting_completeness`），输出总体等级（`high` / `moderate` / `low` / `critical_concern`）、定位、`evidence_quote`（5 级自动核验）及 `impact_on_synthesis`（说明低质量或高偏倚研究如何限制或下调综合结论权重）。

## 3. 检索式与边界约束
- 检索式须包含显式布尔运算符（`AND`/`OR`）、数据库与字段说明、同义词/受控词表、时间/语言限制与分句意图。
- 严格区分前瞻可复用检索协议与实际有限本地快照，严禁虚构实时数据库查询结果或全网 100% 覆盖。
