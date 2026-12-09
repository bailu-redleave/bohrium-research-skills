---
name: academic-presentation-architect
description: >-
  将科研论文与实验材料按指定报告目标、听众背景、时长与页数约束组织为可上台、证据可追溯、可编辑的学术汇报演示文稿（PPTX）：纯标准库 OOXML 母版/版式/起始稿/图形边界体检；动态适配 4:3/16:9/自定义母版尺寸、等比缩放插图防溢出、无重叠起始稿改编（自动清理旧正文与裁除多余尾页）、支持原生可编辑表格/双栏对比/KPI 指标条；执行 12 项确定性审计（页数、时长、唯一结论标题、通用目录词拦截、受众词密度、中英双语 Bigram-Jaccard 讲稿防复读、资源核验、5 级证据映射+跨段提示、页内数字字面保真、tentative 过强论断拦截、Q&A 预案与导出后 OOXML 越界/重叠检查）；输出 content-selection-matrix.csv、slide-evidence-map.csv、LibreOffice PDF/PNG 真实预览与 HTML 交互稿。不适用于扫描 PDF 精读、全文润色或重绘原始数据图。
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib core (OOXML inspector + HTML preview); optional python-pptx/LibreOffice"
---

# 循证学术汇报内容组织引擎（Academic Presentation Architect v2.0）

> **运行预算护栏**：单案例上限 **64 请求 / 900 秒 / 16,384 tokens**。坚持 **2 条核心命令（`init` → 叙事规划写 `deck-spec.json` 与 `answer.md` → `build`）**，控制在 **8–14 步**内交付；导出 PDF/PNG 预览后务必实际复查版面溢出、重叠与图文对齐。

```bash
export SKILL_ROOT="${SKILL_ROOT:-/skills/weekly-skill}"
```

核心引擎 `scripts/deck_engine.py` 仅需 Python 3.9+ 标准库即可完成 OOXML `.pptx`/`.potx` 体检、**12 项汇报质量/保真/几何审计**、HTML 16:9 交互预览及全套 CSV/MD/JSON 交付；安装 `python-pptx` 时基于真实母版/起始稿生成或无重叠改编可编辑 `.pptx`，安装 LibreOffice + `pdftoppm`/`PyMuPDF` 时渲染真实 PDF/PNG 预览。听众画像与叙事骨架见 [references/audience-and-storyline.md](./references/audience-and-storyline.md)。

---

## 第一步：一键体检母版/起始稿、源材料与早期检查点（1 条命令）

先并行读取 `/input/task.md` 与 `/input/case.json`（锁定**硬约束：听众、时长、页数、母版模板、起始稿改编要求与 `output_contract`**），再运行：

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

自动完成：
1. **OOXML 母版与起始稿深度体检**：纯标准库解析 `/input/` 所有 `.pptx`/`.potx`，输出精确幻灯片尺寸（4:3 / 16:9 / 自定义英寸）、母版数、全部 `slideLayout` 索引与名称、每页字数/图形数/标题预览、备注数、字体清单与既有越界/重叠告警，自动区分 `template` 与 `starting_deck`。
2. **多格式源材料与图片尺寸索引**（`/app/work/material-index.json`）：递归索引嵌套 JSON `sections/paragraphs/tables`、JATS XML `<p>/<table-wrap>`（跳过 `ref-list`）、MD/TXT/CSV/PDF 文本单元与全部真实图片的像素宽高及 SHA-256。
3. **预填脚手架与诚实检查点**：写出 `/app/work/case-brief.md`、`/app/work/deck-spec.starter.json`（含 `selection_rationale` 取舍矩阵模板）及不覆盖式早期 `partial` 检查点 `/app/output/result.json`（配 `.checkpoint_sha`）。

---

## 第二步：听众适配、叙事取舍与页级建模（`deck-spec.json` + `answer.md`）

通读 `/app/work/case-brief.md` 与源材料，基于 `deck-spec.starter.json` 写出 `/app/work/deck-spec.json` 与 `/app/work/answer.md`。

### 七条高质量学术汇报红线（拒绝“把论文逐段搬上 PPT”！）

1. **目标 × 听众 × 时长硬对齐 + 显式取舍账本**：
   - 在 `presentation_meta` 写清 `goal_statement`、`audience_type`（`group_meeting` / `thesis_defense` / `grant_review` / `conference_talk` / `cross_disciplinary`）、`target_duration_min`、`target_slide_count`，并在 `selection_rationale` 逐条记录 **`included_main` / `moved_to_backup` / `omitted` 取舍理由**（导出为 `content-selection-matrix.csv`）。
   - 主体页（`is_backup: false`）数量严格匹配题目指定页数；逐页 `duration_min` 之和控制在目标时长 `±12%` 内。
2. **真实母版 / 起始稿无损动态适配**：
   - 引擎按真实母版 `slide_width × slide_height` 动态缩放坐标（4:3 与 16:9 均不越界），插图按真实像素宽高比居中缩放不裁切；
   - `adapt_existing` 改编起始稿时：需原样保留的页设 `"preserve_existing": true`；改写页默认清除旧非标题文本框防叠字，并在 `trim_extra_slides: true` 下安全裁除多余尾页并记入 `change_log`；
   - 支持原生可编辑元素：`table`（`{headers, rows}`）、`columns`（2–3 栏对比）、`kpi_callouts`（最多 4 枚指标卡）、`figure_caption`。若需高度定制脚本排版，可写独立 `python-pptx` 生成 `/app/work/custom.pptx`，通过 `existing_pptx_passthrough` 仍过全套 12 项审计（含 A12 几何越界/重叠检核）与 PDF/PNG 渲染。
3. **每页唯一结论式行动标题（禁空洞目录词！）**：
   - 标题写**一句话结论（Action Title）**，全稿不重名；**A11 自动拦截** `"Results" / "Methods" / "实验结果" / "研究方法" / "结论"` 等纯目录标签。
4. **低密度可读性**：
   - 正文精炼为 3–5 条短要点（`conference_talk <= 50` 词、`thesis_defense <= 65` 词、`group_meeting <= 75` 词），细节下沉到讲稿备注与备用页。
5. **讲稿备注（`speaker_notes`）≠ 复读页面要点**：
   - 配自然口语化讲解（衔接、图表导读、关键数字与过渡句），引擎用**中英双语 Bigram-Jaccard** 检测重合度（`> 0.72` 预警）。
6. **页级证据、数字保真与结论强度克制**：
   - 每页在 `sources` 绑定 `source_id`、`location` 与原文短引 `evidence`（5 级对齐 + 跨段 `suggested_location`），标明 `evidence_strength`（`direct` / `secondary` / `tentative` / `synthesis` / `background` / `not_reported`）。
   - **A9 自动核对**页内小数/百分比数字是否字面见于绑定源文本；**A10 自动拦截** `tentative` 证据配 `"proves/conclusively/确凿证明"` 等夸大措辞。
7. **追问预判与备用页（`qa_prep`）**：
   - 至少准备 **3–5 个**覆盖机制、数据/统计、对照基线与研究局限的追问，绑定 `ref_slide_no`、`backup_slide_no` 与带原文定位的一致回答口径。

---

## 第三步：一键生成/改编 PPTX、渲染预览、12 项审计与终验（1 条命令）

```bash
python3 "$SKILL_ROOT/scripts/deck_engine.py" build \
  --spec /app/work/deck-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json --input /input \
  --work /app/work --output /app/output
```

默认非阻断收敛（`rc=0`，严格拦截加 `--strict`）。自动输出至 `/app/output/`：
- 可编辑 `<stem>.pptx` + 真实渲染 `<stem>.pdf` 与 `slide_previews/*.png`（LibreOffice 可用时）+ 离线 16:9 `<stem>-preview.html`；
- `content-selection-matrix.csv`（源材料取舍矩阵）、`slide-evidence-map.csv`（页级主张↔原文 5 级对齐表）、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、`validation.json` 与严格适配 `output_contract` 的 `result.json`（清除 `.checkpoint_sha`）。

若 `validation.json` 提示 A1–A12 告警（如 A12 形状重叠/越界、A9 未核验数字或 A11 通用标题），修正后重跑 `build` 一次；抽检 `slide_previews/*.png` 确认视觉无误后，最终回复直陈汇报目标与听众取舍、逐页主线表、证据落地率、Q&A 预案摘要、渲染与几何审计状态及 `/app/output/` 完整文件清单。

---

## 异常处理原则

- **缺图 / 图表分辨率不足 / 符号缺失**：在 `uncertainties.source_gap` 标明缺失图号与替代方案，绝不编造图片或数据。
- **缺少 `python-pptx` 或 LibreOffice**：诚实记录 `uncertainties.runtime_blocked`，继续交付 `content-selection-matrix.csv`、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`<stem>-preview.html` 与合规 `result.json`，绝不伪造渲染预览。
