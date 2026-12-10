# 领域规则 — AI 特征保真改写 (`ai-e194e609`)

1. **仅改授权编号段落（如 E01–E08）**：未编号上下文段落严禁改动；已清晰的句段（如 C01 E01）可采用 `keep_as_is` 并说明理由。
2. **数值、引文与锁定术语零丢失**：`check_literal_numbers_preserved`、引文标记与 `locked_terms[]` 100% 锁死。
3. **严禁升级研究阶段**：计划/假设/示例不得改写为已完成或已证实结论。
4. **统一外层契约**：交付 `case_id`、`result`（含逐段替换稿与保真核对表）、`evidence`、`status`、`uncertainties`。
