# 6 探针术语库消融 — `bilingual-term-bank-architect`

| 探针 | 违规模式 | 预期结果 |
|---|---|---|
| P1 | 将编者转述而非逐字原文放入 `evidence.quote` | 阻断 (`FAIL`) |
| P2 | 无任何 `evidence_ids` 的条目违规放入 `terms.json` (`collected`) | 阻断 (`FAIL`) |
| P3 | 非法 `support_type` (`guessed_mapping`) | 阻断 (`FAIL`) |
| P4 | `pending.json` 中状态误标为 `collected` | 阻断 (`FAIL`) |
| P5 | `audit` 模式静默删除旧表 `term_id` (`T01`) 且未记入 `changes.json` | 阻断 (`FAIL`) |
| P6 | `changes.json` 变更条目缺失 `before`/`after` | 阻断 (`FAIL`) |
