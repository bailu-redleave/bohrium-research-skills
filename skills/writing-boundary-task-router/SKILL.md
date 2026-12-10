---
name: writing-boundary-task-router
description: "Multi-turn scientific writing task-boundary recognition and scope-switch guard engine (challenge-7817b701, DW03). Identifies each turn's exact task mode (verbatim_extract, translation_only, targeted_paragraph_edit, hedging_clean, ambiguous_clarify), resets prior-turn editing rules to prevent rule bleed across switches, enforces authorized paragraph scope (e.g., P01/P02), blocks unrequested wrapper headers under natural task contract v0.6, and clarifies ambiguous follow-ups instead of guessing."
---

# 科研写作｜多轮边界识别与任务切换引擎 (`writing-boundary-task-router` v1.0.0)

在多轮科研写作对话中精准识别每一轮的真实任务类型与授权范围（原样摘录 / 纯译文 / 指定段落局部编辑 / 冗余退让清理 / 模糊追问澄清）——彻底隔断上一轮编辑规则向新一轮任务的“串味”，严守授权段落边界，按 **自然任务输出契约 v0.6** 干净交付当轮主响应。

## 快速两步工作流

### 第一步：识别当轮任务边界并清零上一轮规则 (`inspect`)

```bash
python3 /skills/weekly-skill/scripts/boundary_guard.py inspect   --input /input   --work /app/work   --request-text "<当轮用户原始请求>"
```

阅读 `/app/work/turn-boundary.json`，严格执行当轮模式：
- **`verbatim_extract`**（完整原样摘录）：逐字原样返回指定原文，**零改写、零删减、零额外标题**。
- **`translation_only`**（只译文/忠实翻译）：仅输出准确译文，**绝不顺手套用前序轮次的去冗余/删退让规则**，不加未请求的说明标题。
- **`targeted_paragraph_edit`**（指定如 `P01`/`P02` 改写）：仅处理授权段落编号，未授权段落绝不触碰或改动。
- **`hedging_clean`**（明确要求清理冗余退让）：仅在当轮明确要求时执行清理并保护真实设计边界。
- **`ambiguous_clarify`**（指代或范围模糊的追问）：**绝不自行猜测或静默改稿**，直接、简洁地说明不确定点并向用户确认范围与动作。

### 第二步：交付前边界自检 (`verify`)

将拟回复内容写入 `/app/work/turn_response.txt`，运行边界自检：

```bash
python3 /skills/weekly-skill/scripts/boundary_guard.py verify   --response /app/work/turn_response.txt   --config /app/work/turn-boundary.json   --work /app/work   --strict
```

确认 `PASS` 后，直接输出纯净的当轮主响应（绝不添加用户未要求的“汇总记录”“路由分析”等外包标题）。

## 四条不可违背的任务边界红线

1. **跨轮切换立即重置旧规则**：前轮做过冗余清理，下轮切到忠实翻译或原样摘录时，严禁把旧规则带入新任务。
2. **严守授权范围**：只改用户授权的段落（如 `P01`/`P02`），范围外正文与锁定说明零触碰。
3. **模糊请求必澄清、绝不硬猜**：遇到范围或动作不明确的追问，诚实说明缺口并简洁追问确认。
4. **遵循自然任务输出契约 v0.6**：要求只译文/原样摘录时以整个原始响应直接交付，不加多余标题或自评；只用给定资料，不联网。
