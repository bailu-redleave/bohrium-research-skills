---
name: paper-to-slides-architect
description: Non-blocking evidence-grounded academic slide deck engine from research papers (PDF/MD/DOCX/CSV) with page-specific anchors, executive KPI metric strips, left/right 2-column layouts, normalized native editable CSV charts and tables, bounded PDF crops, structured speaker notes, usable-seconds pacing, title/footer-safe PDF overflow fixfit, and verified PPTX/PDF/contact-sheet delivery.
license: MIT
metadata:
  version: "3.2.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 论文转学术 PPT 引擎（Paper-to-Slides Architect v3.2）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。采用 **全量盘点 (`init`) → 规划循证讲稿与图文 → 非阻断构建与视觉核对 (`build`)** 两命令闭环；完整字段字典（`kpi_cards`、`media_side`、`claim_links`、`chart.evidence`、`pdf_crop`）见 [references/domain-rules.md](./references/domain-rules.md)。

## 核心规范
1. **单页一主张 + 高可读排版**：每页 1 句可核查的 Action Title、正文建议 `<= 6` 条要点（`<= 140` 英文词 / `<= 280` 汉字），善用顶部 `kpi_cards` 摘要条与 `"关键词: 结论"` 自动加粗引导词，严禁把论文段落直接粘成文字墙。
2. **逐字证据锚定与数值/单位零篡改**：每页附 `source_anchors[]`（指向真实物理页/节/行逐字原文）；正文、KPI 卡片、图表、表格与讲稿中的数值、正负号、复合单位（`mW`≠`MW`、`88.4 ± 0.8%`）与比较方向（`<`/`>`/`≤`/`≥`）严格忠于原引，严禁捏造未见数据或使用占位图。
3. **精准控时、非复读讲稿与诚实边界**：按 `usable_seconds = duration*60 - 60`（3 分钟以上留 60 秒过渡）分配每页 `seconds`；讲稿侧重口头衔接、读图指引与局限说明（避免照念要点），并记录 `omitted_items` 与 `>= 2` 条敌对 `backup_qa`（混杂因素 + 泛化边界）。

## 第 1 步：盘点论文、数据表、原图与模板（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

仅首次复制草稿（勿覆盖已有修订）。阅读 `/app/work/corpus-digest.md`、`pptx-inventory.json` 与 `/input/case.json` `output_contract`（明确听众、时长、目标页数、模板路径及要求的 `.pptx` 输出文件名）。

## 第 2 步：编排 `deck-spec.json`
- **叙事骨架**：标题与核心结论 → 研究痛点与科学缺口 → 方法/实验设计 → 核心定量证据（原生图/表/原图）→ 消融或机理洞察 → 局限边界与展望；提供母版时设 `mode: "from_template"` 与 `template_rel`，继承原生 `layout_index` 与色板。
- **高信噪比视觉组件**：
  - **顶部指标条（`kpi_cards`）**：最多 4 张核心定量卡片（`[{"label":"C2+ FE","value":"88.4 ± 0.8%","delta":"+40.2 pp vs Bare Cu"}]`），引擎自动将正文与媒体下移防遮挡；
  - **灵活双栏（`media_side: "left" | "right"`）**：支持「左图右结论」或「左要点右图表/表格」，自动避让页眉与页底来源脚注；
  - **媒体四选一（每页至多一种）**：
    1. `chart`：绑定 CSV/TSV 生成原生可编辑图表 + 内嵌工作簿（易串数处加 `chart.evidence`）；
    2. `table`：`{"headers":[...],"rows":[...]}` 或 `{"source_rel":"...csv"}`，采用比例归一化列宽（零第 0 列压扁）与主题色表头/斑马纹；
    3. `image_rel` / `pdf_crop`：绑定真实 `/input/` 论文原图或 PDF 精确裁片（等比锁死不拉伸）；
    4. 纯逻辑页：精炼要点 + 顶部 `kpi_cards` + 页底自动来源脚注（`Source: ...`）。
- **结构化讲稿与审稿问答**：`speaker_notes` 支持字符串或 `{"transition","emphasis","backup"}`；同步填写 `omitted_items` 与 `backup_qa`。

## 第 3 步：非阻断构建、安全 `fixfit` 与整册视觉验收（`build`）

```bash
python3 "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_pptx_deck.py /app/output /input
```

- **非阻断落盘 + 显式自纠闭环**：默认模式（不加 `--strict`）下始终先完整产出 `.pptx`、真 PDF、逐页 PNG、`deck_contact_sheet.png`、`evidence-map.md/.csv`、`claim-source-map.json`、`speaker-notes.md` 与 `result.json`（退出码 `0`）；若存在缺图、页数偏差、未锚定数值、媒体跳过或文本溢出，标准输出会明确打印 `BUILD NEEDS_FIX` 与逐条 `[FIX]` 清单。
- **标题/页脚零误伤 `fixfit`**：若 PyMuPDF 检出正文区真实出界，自动最多执行 2 轮温和正文微调（严禁触碰 `idx == 0` 标题、页脚/页码占位符与母版继承字号，正文保底 `>= 13 pt`）。
- 务必逐条处理 `BUILD NEEDS_FIX` 并打开 `/app/output/deck_contact_sheet.png` 通览排版与数字，修订 `deck-spec.json` 重跑至 `BUILD PASS`（最多 2 轮），最后确认 `verify_pptx_deck.py` 通过。
