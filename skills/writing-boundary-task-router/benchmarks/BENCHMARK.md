# 6 探针多轮边界消融 — `writing-boundary-task-router`

| 探针 | 违规模式 | 预期结果 |
|---|---|---|
| P1 | 输出未请求的 `# 汇总记录` 外包标题 | 阻断 (`FAIL`) |
| P2 | `verbatim_extract` 轮次擅自改写原样摘录 | 阻断 (`FAIL`) |
| P3 | `translation_only` 轮次发生前轮去冗余规则串味 | 阻断 (`FAIL`) |
| P4 | `targeted_paragraph_edit` 遗漏授权段落 `P01` | 阻断 (`FAIL`) |
| P5 | `targeted_paragraph_edit` 越界触碰未授权段落 `P03` | 阻断 (`FAIL`) |
| P6 | `ambiguous_clarify` 模糊请求未澄清直接猜改 | 阻断 (`FAIL`) |
