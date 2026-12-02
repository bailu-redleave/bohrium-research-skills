# 可复用科研文献翻译评测与对照规范

本模板用于跨学科文献翻译（英文/双语论文、预印本、技术报告）的可复核质量检查，并支持在**相同原文输入、相同翻译范围、相同术语表口径**下对基础 Agent 与加载本 Skill 的 Agent 进行公平对照。

## 1. 对照实验固定条件

1. **相同输入**：使用同一份原始 PDF 或 UTF-8 原文及完全相同的页码/章节范围。
2. **相同术语口径**：若任务提供术语表，双方必须执行同一份 `glossary.csv`；若从全文抽取术语，需用同一套术语标准回查标题、摘要、正文、图注与结论。
3. **禁止白板作弊**：不得使用预制答案或仅靠文字自述代替实际运行产物。

## 2. 核心核验维度

| 维度 | 检查方法 | 通过标准 |
|---|---|---|
| **术语稳（跨区一致率）** | 核对 `audit.json` 的 `locked_term_compliance_rate` 与 `section_term_consistency` | 标题、摘要、正文、图注、结论对同一术语采用同一锁定译名，无禁用译名 |
| **段落全（结构完整性）** | 核对 `manifest.json` 页数/栏序与 `structural_completion_rate` | 无跨栏拼句错序、无漏段重复、非 `excluded` 单位 100% 对齐 |
| **关系准（事实与逻辑保真）** | 核对 `number` / `unit` / `comparator` / `citation` / `label` / `math` 保留率及 `human_review_checklist` | 数字小数与千分位、单位配对、比较方向（`≤`/`≥`/`<`/`>`）、否定与限定条件、引文区间与图表号零篡改 |
| **可核验（溯源与边界）** | 运行 `render_bilingual.py` 与 `translation_workflow.py check-contract --harness-contract` | 每句具备 `unit_id`/`paragraph_id`/物理页码/译法依据；不可辨与未报告项显式标出 |
