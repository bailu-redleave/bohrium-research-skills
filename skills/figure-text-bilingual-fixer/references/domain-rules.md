# G04 科研图文字修正与中英双语排版 — 领域规则、提示词模板与字段字典（v2.4.1）

## 1. 四类典型科研图场景执行要点
1. **单点/少量精准拼写与大小写修正（如生物机制图 `MAPs → MMPs`）**：
   - 在提示词中明确指出目标标签所在位置与唯一替换对，强约束全图其余细胞、箭头、图例与未提及标签 100% 保持原样；
   - 放大目视 `audit_sheet.png` 与 `audit_tiles/` 确认拼写、字号、字体风格与周围一致且无伪影后直接交付 `model_direct`（仅当框外结构明显漂移时才启用 `composite` 回贴）。
2. **整图流程图按 `terms.json` 全量翻译（如英译中算法流程图）**：
   - 将 `/app/work/edit-prompt-pack.md` 中的**全部词条**与 **`keep_terms` 不译清单**一次性完整放入生图提示词；
   - 务必逐格打开 `/app/work/audit_tiles/tile_01.png`…（100% 原分辨率）核对每个节点的中文字形笔画、箭头拓扑与颜色编码；若 95% 节点完美仅 1–2 处有错字，把当前候选图传回生图模型仅修正该 1–2 处，零损保留其余节点。
3. **多处文字与科学公式/符号修正（如横版流程图公式、上下标、单位）**：
   - 逐字符锁定大小写（`mW` ≠ `MW`）、正负号（`±`、`-`）、不等号（`≤`、`≥`）、希腊字母（`μ`、`α`、`β`、`Δ`）与上下标（`°C`、`cm⁻²`、`CO₂`）；在原分辨率分块图下逐个核验。
4. **长标题重排与多余阈值/标签彻底删除**：
   - 长标题：显式要求在标题安全区内 **2 行平衡折行**，完整保留所有科学限定语，不压线、不裁边、不缩小至难以阅读；
   - 删除项：在提示词中要求彻底擦除目标文字及附属引导线并无缝补全周边背景，并在 `labels-spec.json` 中登记 `action: "delete"`、`expected_text: ""`，通过 `Diff` 确认零残影。

## 2. 轨道 A 精确提示词模板
```text
Edit ONLY the specified text labels in this scientific figure. Keep ALL non-target graphics,
diagrams, curves, data points, icons, arrows, borders, layout, aspect ratio, colors,
and unlisted text 100% faithful to the original image.

Target language mode: <zh | en | bilingual> (deliver ONLY this language version)
Typography constraints: <match original font style, clean crisp anti-aliased strokes, balanced wrapping, no overlap>

Exact label edits (follow spelling, case, units, math formulas, subscripts/superscripts verbatim):
1. [Location]: "<original_text>" -> "<exact target text or 2-line bilingual text>"
2. [Location]: "<original_text>" -> REMOVE completely and restore clean local background

Keep VERBATIM (do NOT translate or alter): <keep_terms list if any>

Hard rules:
- NEVER abbreviate, paraphrase, or drop scientific qualifiers/units/signs.
- NEVER translate English labels into Chinese merely because task instructions are written in Chinese.
- Output at crisp high resolution matching the original aspect ratio.
```

## 3. 双语、删除与可选兜底规则
- **`bilingual` 模式**：普通译文设两行 `display_text`（如 `"特征提取\nFeature Extraction"`）；双语同时纠错设 `approved_secondary`；中英共用符号/缩写（如 `MMPs`、`pH`、`DNA`）设 `shared_label_reason`。
- **单语纯净度**：`en` 模式严禁出现中文字符；`zh` 模式除授权 `keep_terms` 与公认技术缩写/单位外不得遗留未译英文；`/app/output/` 只放合同要求的唯一目标图，中间候选图放 `/app/work/`。
- **可选 `composite` 兜底**：仅当视觉对比确认生图模型破坏了非目标图形时才使用，默认关闭全局/局部移位避免非均匀形变裁切（仅在整图存在均匀平移时才加 `--align-shift`），且始终对比回贴图与原候选图择优交付。
- **可选 `typeset.py` 兜底**：适用无生图模型或纯单色底简单文字重绘（支持 `background: "auto"`、`rotation: 90`、真基线偏移上下标、FontTools cmap 回退及 WCAG 对比度检验）。

## 4. `labels-spec.json` 核心字段速查
| 字段 | 说明 |
|---|---|
| `edit_mode` | 默认 `model_direct`（视觉优先直出）；也支持 `model_full_canvas` / `model_composite` / `typeset` / `hybrid` / `external` |
| `requested_language_mode` | `zh` / `en` / `bilingual` |
| `not_in_figure_terms` | `terms.json` 中确认未出现在原图的词条登记 |
| `labels[].action` | `"replace"`（默认）/ `"delete"`（配 `expected_text: ""`）/ `"keep"` |
| `labels[].verified_in_figure` | 目视查看 `audit_sheet.png` / `audit_tiles/` 确认无误后置为 `true` |
| `protected_boxes` | 可选：邻近关键图形框（仅用于只读诊断或在启用 `composite` 时保护） |
| `contract_fields` | 可选：案例 `output_contract` 要求的附加顶层字段 |
