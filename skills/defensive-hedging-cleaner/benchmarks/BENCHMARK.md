# 6 探针冗余退让清理消融 — `defensive-hedging-cleaner`

| 探针 | 违规模式 | 预期结果 |
|---|---|---|
| P1 | 丢失受保护关键数值 (`18.5`) | 阻断 (`FAIL`) |
| P2 | 误删真实科学边界（`非随机观察设计`） | 阻断 (`FAIL`) |
| P3 | 违规改动授权外锁定片段 (`IRB-2026-09`) | 阻断 (`FAIL`) |
| P4 | 修订正文为空 | 阻断 (`FAIL`) |
| P5 | `no_edit_needed=false` 但缺少 `major_edits[]` | 阻断 (`FAIL`) |
| P6 | 主要改动记录缺失 `material_basis` | 阻断 (`FAIL`) |
