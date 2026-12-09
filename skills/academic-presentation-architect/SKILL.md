---
name: academic-presentation-architect
description: >-
  将科研论文与实验材料按指定报告目标、听众背景、时长与页数约束组织为可上台、证据可追溯、可编辑的学术汇报演示文稿（PPTX），支持纯标准库 OOXML 母版/版式/起始稿体检、基于真实母版新建或保留原稿改编（python-pptx）、页级唯一行动标题与字数密度控制、讲稿备注去复读检测（Jaccard）、5 级无损页级证据映射（slide-evidence-map.csv）、追问与备用页 Q&A 预案及 LibreOffice PDF/PNG 真实渲染预览。不适用于从零精读解析扫描 PDF、全文润色或重绘原始实验数据图。
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ stdlib core (OOXML inspector + HTML preview); optional python-pptx/LibreOffice"
---

# 循证学术汇报内容组织引擎（Academic Presentation Architect v3.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 叙事规划写 `deck-spec.json` 与 `answer.md` → `build`）**，控制在 **8–14 步**内交付；导出 PDF/PNG 预览后务必实际检查版面溢出与图文对齐。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/deck_engine.py` 仅需 Python 3.9+ 标准库即可完成 OOXML `.pptx`/`.potx` 母版与起始稿体检、8 项汇报质量与证据审计、HTML 16:9 交互预览及全套 CSV/MD/JSON 交付；安装 `python-pptx` 时基于真实母版/起始稿生成或改编可编辑 `.pptx`，安装 LibreOffice + `pdftoppm`/`PyMuPDF` 时自动渲染真实 PDF/PNG 预览。听众画像与叙事骨架见 [references/audience-and-storyline.md](./references/audience-and-storyline.md)。

---

## 第一步：一键体检母版/起始稿、源材料与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（锁定**硬约束：听众、时长、页数、母版模板、起始稿改编要求与 `output_contract`**），再运行：

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **OOXML 母版与起始稿体检**：纯标准库解析 `/input/` 所有 `.pptx`/`.potx`，列出幻灯片尺寸（英寸）、母版数、全部 `slideLayout` 索引与名称、现有每页字数/标题预览、备注数与嵌入字体，自动区分 `template`（母版新建）与 `starting_deck`（保留原稿改编）。
2. **源材料与图表资产索引**（`/app/work/material-index.json`）：索引论文段落 ID、Markdown/TXT/PDF 文本单元与全部真实图片文件（SHA-256）。
3. **预填脚手架与诚实检查点**：写出 `/app/work/case-brief.md`、`/app/work/deck-spec.starter.json` 及不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：听众适配、叙事取舍与页级建模（`deck-spec.json` + `answer.md`）

通读 `/app/work/case-brief.md` 与源材料，基于 `deck-spec.starter.json` 写出 `/app/work/deck-spec.json` 与 `/app/work/answer.md`。

### 六条高质量学术汇报红线（拒绝“把论文逐段搬上 PPT”！）

1. **目标 × 听众 × 时长硬对齐**：
   - 在 `presentation_meta` 明确 `goal_statement`、`audience_type`（`group_meeting` / `thesis_defense` / `grant_review` / `conference_talk` / `cross_disciplinary`）、`target_duration_min`、`target_slide_count` 与 `selection_rationale`（**写清取舍：保留了什么、删掉了什么/挪进备用页、为什么**）。
   - 主体页（`is_backup: false`）数量严格匹配题目指定页数；逐页 `duration_min` 之和控制在目标时长 `±12%` 内。
2. **真实母版 / 起始稿尊重**：
   - 若输入含母版模板（`from_template`）或起始稿（`adapt_existing`），**必须保留其真实母版/版式与主题**；如需复杂定制排版（双栏表格/精细视觉），可用 `python-pptx` 脚本直接基于该母版生成 `/app/work/custom.pptx`，再在 `deck-spec.json` 设 `existing_pptx_passthrough` 走 `build` 完成 8 项审计与 PDF/PNG 渲染。
3. **每页唯一行动标题 + 低密度可读性**：
   - 标题写**一句话结论（Action Title）**而非“实验结果”“方法”等空洞目录词，全稿不重名。
   - 正文精炼为 3–5 条短要点（`conference_talk <= 50` 词、`thesis_defense <= 65` 词、`group_meeting <= 75` 词），把细节下沉到讲稿备注与备用页。
4. **讲稿备注（`speaker_notes`）≠ 复读页面要点**：
   - 每页必须配自然口语化讲解备注（含开场衔接、图表导读、关键数字与过渡句），引擎自动计算备注与正文 Jaccard 重合度（`> 0.72` 预警）。
5. **页级证据映射与结论强度克制**：
   - 每页核心论断在 `sources` 绑定 `source_id`、`location`（精确 `paragraph_id`/页码/图表号）与原文短引 `evidence`，并诚实标注 `evidence_strength`（`direct` / `secondary` / `tentative` / `synthesis` / `background` / `not_reported`）；**数字、公式符号与图表引用绝不篡改或越级夸大**。
6. **追问预判与备用页（`qa_prep`）**：
   - 至少准备 **3–5 个**针对机制、数据/统计、对照基线与研究局限的高概率追问，绑定 `ref_slide_no`、备用页 `backup_slide_no` 与带原文定位的一致回答口径。

---

## 第三步：一键生成/改编 PPTX、渲染预览、8 项审计与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" build \
  --spec /app/work/deck-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，严格拦截可加 `--strict`）。自动输出至 `/app/output/`：
- 可编辑演示稿 `<stem>.pptx`（基于真实母版/起始稿）+ 真实渲染的 `<stem>.pdf` 与 `slide_previews/*.png`（若 LibreOffice 可用）+ 离线 16:9 `<stem>-preview.html`；
- `slide-evidence-map.csv`（每页主张↔原文定位 5 级对齐表）、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、`validation.json` 与严格适配 `output_contract` 的 `result.json`（清除 `.checkpoint_sha`）。

若 `slide_previews/*.png` 已生成，抽检关键页确认无文字裁切、重叠或字体缺失；最终回复中直陈汇报目标与听众取舍、逐页主线表、证据落地率、Q&A 预案摘要、渲染核验状态及 `/app/output/` 完整文件路径。

---

## 异常处理原则

- **缺图 / 图表分辨率不足 / 符号缺失**：在 `uncertainties.source_gap` 标明缺失图号与替代方案（如占位说明/文字表），绝不编造图片或数据。
- **缺少 `python-pptx` 或 LibreOffice**：诚实记录 `uncertainties.runtime_blocked`，继续交付 `slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`<stem>-preview.html` 与合规 `result.json`，绝不伪造渲染预览。
