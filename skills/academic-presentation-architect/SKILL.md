---
name: academic-presentation-architect
description: >-
  将科研论文与实验材料按指定报告目标、听众背景、时长与页数约束组织为可上台、证据可追溯、可编辑的学术汇报演示文稿（PPTX），支持零转义多文件 === 块协议与幂等页级覆盖、纯标准库 OOXML 母版/版式/起始稿体检、基于真实母版新建或保留原稿改编（python-pptx）、真实 PDF 渲染回检与溢出字号/行距自动修复（fixfit）、结论强度不得越级锁、Q&A 缓冲与分秒时间表、三段式讲稿备注去复读检测（Jaccard）、5 级无损页级证据映射及追问/备用页跳页核验。不适用于从零精读解析扫描 PDF、全文润色或重绘原始实验数据图。
license: MIT
metadata:
  version: "4.0.0"
  compatibility: "Python 3.9+ stdlib core (OOXML inspector + === block DSL + HTML preview); optional python-pptx/PyMuPDF/LibreOffice"
---

# 循证学术汇报内容组织引擎（Academic Presentation Architect v4.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 零转义 `===` 块或 `deck-spec.json` 规划 → `build`）**，控制在 **8–14 步**内交付；导出 PDF/PNG 预览后核查 `fixfit` 修复记录与关键页视觉对齐。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/deck_engine.py` 仅需 Python 3.9+ 标准库即可完成 OOXML `.pptx`/`.potx` 母版与起始稿体检、零转义多文件 `===` 块解析、16 项汇报质量与证据审计、时间表 `time-plan.md`、HTML 16:9 交互预览及全套 CSV/MD/JSON 交付；安装 `python-pptx` 时基于真实母版/起始稿生成或改编可编辑 `.pptx`；安装 LibreOffice + PyMuPDF 时自动执行 **2 轮真实 PDF 渲染回检与溢出文本框字号/行距自动修复（fixfit）**。听众画像见 [references/audience-and-storyline.md](./references/audience-and-storyline.md)，块模板见 [assets/deck-blocks-template.txt](./assets/deck-blocks-template.txt)。

---

## 第一步：一键体检母版/起始稿、源材料与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（锁定**硬约束：听众、时长含 Q&A 缓冲、页数、母版模板、起始稿改编要求与 `output_contract`**），再运行：

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **OOXML 母版与起始稿体检**：纯标准库解析 `/input/` 全部 `.pptx`/`.potx` 的尺寸、母版数、全部 `slideLayout`、现有每页字数/标题预览、备注与字体，区分 `template` 与 `starting_deck`。
2. **源材料与图表资产索引**（`/app/work/material-index.json`）：索引 JSON/JATS XML/MD/TXT/PDF 文本单元与全部真实图片尺寸/SHA-256。
3. **双脚手架与诚实检查点**：写出 `/app/work/case-brief.md`、零转义 `/app/work/deck-blocks.starter.txt`、`/app/work/deck-spec.starter.json` 及不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：叙事取舍、证据锚定与分批编写（优先零转义 `===` 块）

通读 `/app/work/case-brief.md` 与源材料，**推荐按批次写 1–3 个纯文本 `===` 块文件**（如 `/app/work/talk_01.txt`、`talk_02.txt`；避免巨型 JSON 引号/反斜杠转义失误；同名 `=== slide s4` 或 `=== qa q1` 后写自动幂等覆盖；亦可继续使用 `--spec deck-spec.json`），外加 `/app/work/answer.md`。

### 七条高质量学术汇报红线（拒绝“把论文逐段搬上 PPT”！）

1. **目标 × 听众 × Q&A 缓冲时长硬对齐**：
   - 在 `=== brief` 写清 `goal`、`success_test`、`audience_type`（`group_meeting` / `thesis_defense` / `grant_review` / `conference_talk` / `cross_disciplinary`）、`concerns`、`duration_min`、`qa_buffer_sec`（若有问答/换场缓冲如 `60`）与 `target_slide_count`。
   - 主体页（`is_backup: false`）严格匹配目标页数；各页 `seconds` 之和对齐可用主讲时长 `±12%`，单页避免 `<15s`（无独立论断）或 `>150s`（未拆分）；必写 `=== omit` 取舍记录（保留/挪入备用页/删去及原因）。
2. **真实母版 / 起始稿尊重**：
   - 保留真实母版/版式与主题；复杂自定义排版可用 `python-pptx` 生成 `/app/work/custom.pptx`，在 `=== brief` 设 `existing_pptx_passthrough` 走 `build` 完成 16 项审计与 `fixfit` 渲染闭环。
3. **每页唯一行动标题 + 低密度可读性**：
   - 标题写**一句话结论（Action Title）**而非“实验结果/方法”等目录词，全稿不重名；正文 3–5 条短要点（`conference_talk <= 50` 词、`thesis_defense <= 65` 词、`group_meeting <= 75` 词），跨领域听众用 `gloss: 缩写 = 通俗解释`。
4. **三段式讲稿备注 ≠ 复读要点**：
   - 支持 `emphasis`（页面未写的口语强调与图表导读）、`backup_note`（该页潜在质疑口径）与 `transition`（衔接下一页过渡句）；引擎校验 Jaccard 防复读（`>0.72` 预警）及语速是否超出单页配时（`>195 wpm` 预警）。
5. **页级 5 级证据映射 + 结论强度锁**：
   - 每页核心论断用 `source: source_id | location | verbatim_quote` 绑定原文定位并标注 `evidence_strength`（`direct`/`synthesis`/`secondary`/`tentative`/`background`/`not_reported`）；**结论页强度严格不得高于最弱关键结果页**（触发 `A14 CONCLUSION_ABOVE_EVIDENCE`），数字与符号绝不越级夸大。
6. **四类追问 Q&A 预案与跳页核验**：
   - 准备 **3–6 个** `=== qa` 追问，覆盖 **mechanism（机制/方法）、data（数据/统计）、control（对照/基线）、limitation（局限/泛化/混杂）** 四桶，绑定有效 `ref_slide_no`/`backup_slide_no` 跳页与原文证据定位。
7. **真实渲染回检与溢出自动修复（fixfit）**：
   - `build` 经 LibreOffice 渲染 PDF 后，用 PyMuPDF 实测每个文本框渲染坐标是否 `OVERFLOW`/`OFF_PAGE`，自动执行至多 **2 轮**等比缩字号（正文不低于 `10.5pt`、标题不低于 `16pt`）与行距收紧并重渲 PDF/PNG，全部修复记入 `change_log` 与 `validation.json`。

---

## 第三步：一键生成/改编 PPTX、fixfit 渲染、16 项审计与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" build \
  --blocks /app/work/talk_01.txt /app/work/talk_02.txt \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --work /app/work --output /app/output
```

如需补充 `case.json` 额外顶层契约字段可加 `--answers /app/work/answers.json`；默认非阻断收敛（`rc=0`，严格拦截可加 `--strict`）。自动输出至 `/app/output/`：
- 可编辑 `<stem>.pptx`（经真实渲染 `fixfit` 修复）+ `<stem>.pdf` + `slide_previews/*.png` + 离线 16:9 `<stem>-preview.html`；
- `time-plan.md`、`content-selection-matrix.csv`、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、`validation.json` 与严格适配 `output_contract` 的 `result.json`（清除 `.checkpoint_sha`）。

最终回复直陈汇报目标与听众取舍、逐页主线与分秒配速、证据落地率、Q&A 四桶覆盖、`fixfit` 渲染核验结果及 `/app/output/` 完整路径。

---

## 异常处理原则

- **缺图 / 分辨率不足 / 符号缺失**：写入 `=== uncertainty source_gap`，说明缺失图号与替代方案，绝不编造图片或数据。
- **缺少 `python-pptx`、PyMuPDF 或 LibreOffice**：诚实记录 `uncertainties.runtime_blocked`，继续交付全套 MD/CSV/HTML 与合规 `result.json`，绝不伪造渲染预览。
