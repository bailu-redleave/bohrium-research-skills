# Academic Presentation Architect (`academic-presentation-architect` v2.0.0)

循证、可编辑、母版感知的学术汇报 PPTX 组织与 12 项确定性审计 Skill（纯 Python 3.9+ 标准库底座；自动联动 `python-pptx` 与 LibreOffice / `pdftoppm` / `PyMuPDF`）。

## 核心能力

1. **纯标准库 OOXML 深度体检（`init`）**：解析 `.pptx`/`.potx` 精确尺寸（4:3 / 16:9 / 自定义）、母版数、全部 `slideLayout`、现有页字数/图形数、备注、字体及越界/重叠情况；同步索引嵌套 JSON、JATS XML、MD/TXT/CSV/PDF 及图片像素宽高与 SHA-256。
2. **动态尺寸缩放 + 无重叠起始稿改编（`build`）**：
   - 自动按真实母版 `slide_width × slide_height` 缩放，彻底避免 16:9 坐标在 4:3 模板右溢；
   - 插图按真实像素宽高比居中适配，避免竖图冲出底边；
   - `adapt_existing` 支持 `preserve_existing` 原样保留、清理旧非标题文本框防叠字、自动裁除多余尾页并记入 `change_log`；
   - 原生支持可编辑 **PPTX 表格**（`table`）、**2–3 栏对比**（`columns`）、**KPI 指标条**（`kpi_callouts`）与 **图注**（`figure_caption`）；
   - 兼容 `existing_pptx_passthrough`，让手工精调的 `.pptx` 同样经过全套 12 项审计与 PDF/PNG 渲染。
3. **12 项确定性审计（A1–A12）**：页数匹配、时长 `±12%`、唯一行动标题、受众词密度、中英双语 Bigram-Jaccard 讲稿防复读、图片资产核验、5 级无损证据对齐（+ 跨段 `suggested_location`）、Q&A 备答、**A9 页内数字字面保真**、**A10 `tentative` 过强论断拦截**、**A11 通用目录词标题拦截**、**A12 导出后 OOXML 越界与重叠检核**。
4. **完整可复核交付**：`<stem>.pptx`、`<stem>.pdf` + `slide_previews/*.png`（LibreOffice 可用时）、`<stem>-preview.html`、`content-selection-matrix.csv`、`slide-evidence-map.csv`、`speaker-notes.md`、`qa-prep.md`、`deck-audit-report.md`、`validation.json` 与 `result.json`。

## 目录结构

| 路径 | 用途 |
|---|---|
| [SKILL.md](SKILL.md) | Agent 调用剧本（`init -> build` 2 命令闭环） |
| [SUBMISSION.md](SUBMISSION.md) | 提交自述（好任务 / 好作品 / 好效果） |
| [REVIEWER_GUIDE.md](REVIEWER_GUIDE.md) | 5 分钟离线复核手册 |
| [scripts/deck_engine.py](scripts/deck_engine.py) | OOXML 体检、PPTX 构建/改编与 12 项审计主引擎 |
| [scripts/core_guardrails.py](scripts/core_guardrails.py) | 通用 Harbor 护栏与严格合同校验 |
| [references/audience-and-storyline.md](references/audience-and-storyline.md) | 5 类受众画像、时长分配、证据强度与 12 项审计口径 |
| [assets/storyline-presets.json](assets/storyline-presets.json) | 5 类学术汇报叙事预设 |
| [examples/minimal-demo/](examples/minimal-demo/README.md) | 可直接运行的合成演示（非正式评测案例） |
| [benchmarks/run_ablation.py](benchmarks/run_ablation.py) | 7 组离线同输入消融基准 |
| [tests/test_workflow.py](tests/test_workflow.py) | 8 项离线回归单测 |

## 快速开始

```bash
python3 -B scripts/deck_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/ppt_work --output /tmp/ppt_out

python3 -B scripts/deck_engine.py build \
  --spec /tmp/ppt_work/deck-spec.starter.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/ppt_work --output /tmp/ppt_out --no-render
```

## 依赖与许可

- **必需**：Python 3.9+ 标准库。
- **可选**：`python-pptx`（生成/改编 `.pptx`）、LibreOffice + `pdftoppm` / `pymupdf`（渲染真实 PDF/PNG 预览）。
- **许可**：MIT License（见 [LICENSE.txt](LICENSE.txt)）。
