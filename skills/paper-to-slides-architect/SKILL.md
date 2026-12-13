---
name: paper-to-slides-architect
description: Build evidence-grounded academic slide decks directly from research papers (PDF/MD/DOCX/CSV) with page-specific anchors, native editable CSV charts, bounded PDF figure crops, structured speaker notes, usable-seconds pacing, automatic PDF overflow fixfit repair, and verified PPTX/PDF delivery.
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 论文转学术 PPT 引擎（Paper-to-Slides Architect v3.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点原稿 (`init`) → 规划循证讲稿与图文 → 构建、自动 `fixfit` 防溢出与预览核对 (`build`)** 两命令闭环；详尽字段字典（`claim_links`、`chart.evidence`、`pdf_crop`、结构化讲稿与敌对 Q&A）见 [references/domain-rules.md](./references/domain-rules.md)。

## 硬红线
1. **单页单一结论标题 + 严禁文字墙**：每页 1 句可核查的 Action Title、正文 `<= 6` 条要点（`<= 140` 英文词 / `<= 280` 汉字），严禁把整段论文粘进页面。
2. **逐字证据锚定与数值/单位/不等号零篡改**：每页必带 `source_anchors[]`（指向真实物理页/节/行逐字原文）；正文、图表、讲稿的数值、复合单位（`mW`≠`MW`）、正负号与比较方向（`<`/`>`/`≤`/`≥`）严格忠于原引，禁止把示意图冒充实测结果。
3. **精准控时、去复读讲稿与诚实边界**：按 `usable_seconds = duration*60 - 60`（3 分钟以上留 60 秒过渡）分配每页 `seconds`；讲稿补充过渡、读图指引与局限（不复读要点），并记录 `omitted_items`（因时长主动删减的论文细节）与 `>= 2` 条敌对 `backup_qa`（混杂因素 + 泛化边界）。

## 第 1 步：盘点论文、数据表、原图与模板（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

只首次复制规格（勿覆盖修订）。阅读 `/app/work/corpus-digest.md`、`pptx-inventory.json` 与 `/input/case.json` `output_contract`（明确听众、时长、页数目标、模板路径及要求的 `.pptx` 输出文件名）。

## 第 2 步：按论文逻辑编排 `deck-spec.json`
- **页序骨架**：研究问题与核心结论 → 关键方法/实验设计 → 核心定量证据（原生图/表/原图裁片）→ 局限、适用边界与下一步；有模板时设 `mode: "from_template"` 与 `template_rel` 并沿用真实 `layout_index`，不得覆盖母版主题。
- **图与表四选一（每页至多一种媒体）**：
  1. 原始分类/数值表 → `chart` 绑定 CSV/TSV（生成原生可编辑图表+内嵌工作簿；易串数时加 `chart.evidence` 与 `require_all_cells: true`）；
  2. 多组指标/消融对比表 → `table`（`{"headers":[...],"rows":[...]}` 或 `{"source_rel":"...csv"}`，生成按列宽自适应的原生可编辑表格，含深蓝表头、斑马底纹与大表自动缩字）；
  3. 论文原图 → `image_rel`（PNG/JPG）或 `pdf_crop`（`source_rel`、`page`、`rect_pt` + `caption` + 同页 `source_anchors`）；
  4. 纯逻辑/方法页 → 精炼要点（支持 `"关键词: 内容"` 自动加粗引导词）+ 结论标题 + 自动页底来源脚注。
- **结构化讲稿与严谨论证**：`speaker_notes` 支持字符串或 `{"transition": "...", "emphasis": "...", "backup": "..."}` 对象；多组易串数处补充 `claim_links`；结论措辞强度不超过最弱证据强度。

## 第 3 步：构建、自动 `fixfit` 溢出修复与视觉复核（`build`）

```bash
python3 "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 /app/output/verify_pptx_deck.py /app/output /input
```

脚本自动构建原生 `.pptx`、导出真 PDF 并用 PyMuPDF 核查字号/缺字/越界、输出逐页溯源表 `evidence-map.md`/`evidence-map.csv`；**若检测到 PDF 文本溢出，自动执行最多 2 轮 `fixfit` 定点缩字与收行距并重渲 PDF 留痕**，同时把全部页面 PNG 拼合为单张总览审核板 `/app/work/deck_contact_sheet.png`。一图通览全部页面检查截断、遮挡、表格列宽与坐标轴，按 `validation.json` 修正后重跑至 `BUILD PASS`。默认非阻断收敛（退出码 `0`），最终回复简明汇报页序规划、控时、证据绑定与 `/app/output/` 交付清单。
