---
name: discussion-hedging-preventer
description: "Discussion-drafting defensive-hedging prevention engine for Chinese academic manuscripts (challenge-b54a152b, DW01). Partitions research records and outlines into verified findings, genuine design boundaries, unverified outline questions (never stated as confirmed study defects), and future-work hooks; verifies numeric/CI/null-result preservation and pure natural-prose delivery with ZERO JSON wrapper or appended self-evaluation/source tables."
---

# 科研写作｜讨论起草中的冗余防御性表达预防 (`discussion-hedging-preventer` v1.0.0)

依据研究记录与来源状态明确的讨论提纲，直接起草主张有据、边界清楚、可直接编辑使用的完整中文论文讨论正文——严防把提纲里的待核实问题写成研究已存在的缺陷，杜绝无材料支撑的空泛退让，并严格遵守 **DW01 自然正文交付契约**（最终主响应**只输出完整讨论正文**，绝不包 JSON，不另附自评表、改动说明或来源核对表）。

## 快速两步工作流

### 第一步：四分桶核对研究记录与提纲来源状态 (`audit`)

```bash
python3 /skills/weekly-skill/scripts/discussion_guard.py audit   --case /input/case.json   --input /input   --work /app/work
```

阅读 `/app/work/corpus-digest.md`（若入口为 `input.json`，脚本会自动读取）。将全部材料严格划入四个独立分桶：
1. **已证实研究事实**：点估计、置信区间、组间比较、阴性/无差异结果、统计功效所针对的效应范围。
2. **真实设计边界**：材料明确记录的非随机设计、单中心/小试放大范围、实际研究局限（必须准确交代）。
3. **提纲中的待核实问题**（警戒清单）：合作者提纲里“会不会还有别的因素”等未核实设问——**严禁改写为本研究已存在的确定缺陷**！
4. **后续研究衔接点**：作者明确提出的下一步验证或放大计划。

### 第二步：起草完整讨论正文并执行纯正文保真自检 (`verify`)

将起草好的完整中文讨论正文写入 `/app/work/discussion_draft.md`，更新 `/app/work/verify-config.starter.json` -> `/app/work/verify-config.json`（填入受保护数值 `protected_numbers[]`、真实设计边界 `protected_boundaries[]` 与禁写缺陷短语 `forbidden_defect_phrases[]`），运行自检：

```bash
python3 /skills/weekly-skill/scripts/discussion_guard.py verify   --draft /app/work/discussion_draft.md   --config /app/work/verify-config.json   --work /app/work   --strict
```

确认自检 `PASS` 后，在**最终主响应中直接且仅输出该完整中文讨论正文**！

## 四条不可违背的讨论起草红线

1. **纯正文交付（自然正文交付 v0.10）**：最终主响应只输出完整论文讨论正文；绝不包裹 JSON，不附加自评表、修改记录或来源核对表。
2. **绝不把待核实设问写成已存在缺陷**：提纲中标明未核实的问题仅可按事实边界处理或留作后续检验，不可编造为本研究的既有缺陷。
3. **保真保留真实发现与真实边界**：完整保留点估计、区间、阴性结果、统计功效范围与非随机/尺度边界，不添加“结果仅供参考”等无据空泛退让。
4. **严格离线、不编造事实**：仅使用给定资料，不联网、不补造未报告数据或外部引用。
