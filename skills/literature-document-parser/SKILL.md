---
name: literature-document-parser
description: 解析 born-digital 或扫描版科研 PDF，实现高精度多栏阅读顺序还原、三线表/跨页续表/合并单元格重建、上下标与公式编号保真、章节元数据与参考文献结构化、扫描件预处理 OCR，并完成任务要求的全文提取、表格/公式结构化、翻译、问答或核验。用户提供 PDF 并要求读取、解析、提取、核验、翻译或据文结构化时触发；需要页码、区块、行号、表格单元格或公式编号回溯证据时优先使用。不用于脱离 PDF 原文的一般科研问答或纯网页阅读。
---

# 科研 PDF 证据链结构化解析（v2.0）

将真实科研 PDF 确定性解析为**提得全、排得对、拆得清、核得回**的结构化产物，再围绕 `task.md` 交付可复核结果。图表与公式默认按结构元素提取与保真；仅当任务明确要求时解释其科学含义。

## 5 步标准执行流

设 `SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"`（独立使用时替换为本 Skill 目录）。所有脚本仅依赖标准库与环境已有后端，**禁止在运行时联网安装依赖**。

### 第 1 步：读清任务合同并建立初始检查点

1. 完整读取 `/input/case.json` 和 `/input/task.md`，锁定精确的 `case_id`、任务范围、语言、输出格式以及 `output_contract` 的**全部声明字段**（平台评测以原合同全字段为准，优先级高于通用后备模板）。
2. 运行初始化脚本，盘点 `/input` 中所有 PDF（含 SHA-256 与页数）并写入不覆盖已有结果的早期检查点：

```sh
python3 "$SKILL_DIR/scripts/validate_result.py" init \
  --case /input/case.json --input /input --output /app/output
```

### 第 2 步：运行确定性解析器（每份 PDF 独立目录）

对每份输入 PDF 分别执行（输出目录必须为新的空目录，避免混用旧产物）：

```sh
python3 "$SKILL_DIR/scripts/parse_pdf.py" \
  --input "/input/<paper.pdf>" \
  --output "/app/work/parsed/<stem>" \
  --ocr auto --ocr-lang auto
```

- 任务明确限定页码范围时加 `--first-page N --last-page M`（输出始终保留从 1 开始的 **PDF 物理页码**）。
- 中文或中英混排扫描件默认由 `--ocr-lang auto` 自动匹配已安装语言包（如 `chi_sim+eng`），也可显式指定。
- 核心产物一览：

| 产物 | 用途 |
|---|---|
| `overview.md` | **首选速览（<4 KB）**：元数据、章节树、表格/续表清单、公式清单、页质量与需核查目标 |
| `document.md` | **正文阅读主件**：真实多栏阅读顺序、保留 `^{上标}`/`_{下标}`、页内表格直嵌、`[block_id]` 锚点；页眉页脚/水印/脚注分离 |
| `document.json` | **权威原始记录**：逐字原文行、span 几何、双栏/跨页续接链、保留的原始文本层与 OCR 层、论文元数据 |
| `tables.md` / `tables.json` | **混合表格结果**：PyMuPDF + 三线表（Booktabs）矢量规则 + pdfplumber + 无边框后备；含多层表头 `colspan`/`rowspan`、HTML、脚注与跨页合并表 `logical_tables` |
| `formulas.md` / `formulas.json` | **公式与符号对照**：独立公式编号、原文 vs 重建 `rich_text`/LaTeX 候选、堆叠分式与 `glyph_risk` 审计 |
| `sections.json` / `references.json` / `figures.json` | 多级章节路径、切分后的参考文献条目、嵌入图 + 矢量图区域 + 题注配对 |
| `qc_report.json` / `manifest.json` | 页级质量分类、警告列表、`targeted_visual_review_targets` 与文件 SHA-256 清单 |

### 第 3 步：按任务精准读取，直达核心结构

先读 `overview.md` 掌握全局，再按任务类型查阅对应产物（详单见 [references/task-playbooks.md](references/task-playbooks.md)）：

- **全文/章节/元数据/翻译/问答**：通读 `document.md` 与 `sections.json`，跨栏/跨页断句参考 `document.json["continuations"]`。译文保留数值、单位、上下标与否定限定，证据引文一律用原文。
- **复杂表格与跨页续表**：读取 `tables.md` 与 `tables.json` 的 `cell_objects`（1-based `row`/`column`/`colspan`/`rowspan`/`source_line_ids`）与 `logical_tables`；`<null>`、空串与 `0` 严格区分。
- **公式与特殊字符**：读取 `formulas.md` 与 `formulas.json`，对照 `text`（原文）与 `latex_candidate`（重建）。
- **扫描件与乱码页**：查看 `qc_report.json` 的 `page_types`、`ocr_succeeded_pages`、`dual_layer_diff` 与 `suspicious_tokens`。

### 第 4 步：证据锚定与按需精准视觉核查（节省预算）

1. **回查精确原文锚点**（支持多份 PDF、印刷连字 `ﬁ/ﬂ`、软连字符与跨行/跨页断词、原生层/OCR 层冲突检测及表格/公式同步检索）：

```sh
python3 "$SKILL_DIR/scripts/find_evidence.py" \
  --document "/app/work/parsed/<stem>/document.json" \
  --quote "<关键词或引文>" \
  --match-mode typography --text-layer both \
  --tables "/app/work/parsed/<stem>/tables.json" \
  --formulas "/app/work/parsed/<stem>/formulas.json" \
  --source-pdf "/input/<paper.pdf>"
```

2. **精准裁图核查（仅对真正需要目视确认的目标）**：当 `qc_report.json["targeted_visual_review_targets"]` 非空（如含合并表头/无边框表格、`glyph_risk != "clean"` 的公式、OCR 扫描页、或任务直接依赖的图片型表/图）时，一键裁切高 DPI 局部图：

```sh
python3 "$SKILL_DIR/scripts/render_inspect.py" \
  --pdf "/input/<paper.pdf>" \
  --parsed-dir "/app/work/parsed/<stem>" \
  --flagged-only --output "/app/work/crops" --dpi 260
```

也可用 `--target p0002_t01` 或 `--page 1` 指定单目标。**对于 `qc_report.json` 无警告且 `glyph_risk == "clean"` 的标准 born-digital 页面，不要浪费请求预算逐页渲染，也不要因此将已完成的任务降级为 `partial`。**

### 第 5 步：交付落盘与合同全量校验

1. 将最终解析产物复制到 `/app/output/parsed/`（多 PDF 时各自子目录 `/app/output/parsed/<stem>/`），并按 `task.md` 生成要求的可编辑产物（如 Markdown/JSON/CSV/HTML）。
2. 按 [references/output-contract.md](references/output-contract.md) 写出 `/app/output/result.json`：
   - 严格保留 `case_id` 及原始 `output_contract` 的全部声明字段；若合同设置 `additionalProperties: false`，不得向顶层添加未声明键（审计详情另存独立文件）。
   - 每个关键结论、数值、表格值或公式均附物理页码、区块/行/表/公式 ID 与逐字原文引文。
   - **诚实边界**：论文未报告的字段、材料间冲突、不可读/缺失页或工具缺失，均单独写清原因与影响，**禁止猜补或把推断写成原文事实**。
3. 运行交付校验并修复所有报错：

```sh
python3 "$SKILL_DIR/scripts/validate_result.py" check --harness-contract \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --parsed-dir /app/output/parsed \
  --source-pdf "/input/<paper.pdf>"
```

## 状态判定与异常处理

- **`success`**：任务要求的范围与关键证据已完整覆盖并完成必要校验，无影响结论的未解决读取失败。
- **`partial`**：已产出可用结果，但存在未读页、无 OCR 工具的扫描页、未解出的图片型表、截断页范围或关键乱码未解决；须逐项列出页码、原因与人工接管位置。
- **`unreadable` / `refused`**（或合同等价枚举）：加密 PDF 无密码、损坏文件或完全无可读内容时如实报告，不靠文件名或先验知识编造答案。

常见异常处置：
- **加密 PDF**：`parse_pdf.py` 返回退出码 `4`，如实报告需要密码，不尝试破解。
- **无文字层扫描件且缺 Tesseract**：`qc_report.json` 记录 `ocr_unavailable` 与受影响页码；优先用 `render_inspect.py` 渲染关键页供视觉读取，仍无法读取则保留 `partial`。
- **乱码/损坏字体（CMap 缺失、PUA/`(cid:)` 泛滥）**：`ocr_engine` 自动分类为 `garbled_font_encoding` 并触发预处理 OCR（保留原始层供对比）。
- **同一策略失败两次即切换或止损**，在 64 次请求 / 900 秒预算内优先保证有效的 `result.json` 与可核验产物落盘。

## 依赖、配置与维护边界

- **运行依赖**：Python 3.10+（核心全标准库）；文字后端优先 `PyMuPDF`（含矢量规则/三线表/字号基线/裁图），无 PyMuPDF 时自动回退 Poppler `pdftotext -bbox-layout`；可选 `pdfplumber`（表格交叉校验）、`Pillow`+`NumPy`（扫描预处理：灰度/对比度/纠偏/Otsu 二值化）、`Tesseract`（OCR）。
- **坐标与页码约定**：页码一律为 1-based **PDF 物理页码**；坐标 `[x0, y0, x1, y1]` 单位为 PDF point，采用应用旋转后的可见页面左上角坐标系（`displayed_page_top_left`）。
- **适用边界与方法说明**：详见 [references/methodology-and-benchmarks.md](references/methodology-and-benchmarks.md)；最小合成输入/输出样例见 [examples/minimal_case.json](examples/minimal_case.json) 与 [examples/minimal_output_example.json](examples/minimal_output_example.json)。
- **本地回归与基线对照**：运行 `python3 tests/test_suite.py`（端到端测试）与 `python3 tests/benchmark_compare.py`（与原始 `PyMuPDF get_text()` 基线同输入对照）。
