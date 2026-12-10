---
name: literature-document-parser
description: 解析 born-digital 或扫描版科研 PDF，恢复多栏阅读顺序、章节层级、首页元数据、三线表/复杂合并表格（格槽守恒校验与 header_path 父子表头路径）/跨页续表、公式上下标与特殊字符、图表题注与脚注/参考文献，执行独立词召回/节号缺口自检与按需局部裁图核验，并通过 assemble --answers 一键装配严格合规的 result.json 与可编辑解析产物。适用于需物理页码、区块、表格单元格或原文引文作证据的解析、提取、翻译或据文问答；不用于无 PDF 的一般科研问答。
metadata:
  version: "3.0.0"
---

# 科研 PDF 证据链解析引擎（v3.0）

> **预算护栏（64 请求 / 900 秒 / 16,384 tokens）**：坚持 **3 步紧凑闭环（① `init` + `parse_pdf.py` → ② 读 `overview.md`/`clean_paper.md` 与高风险局部裁图并写零转义 `answers.txt` → ③ `validate_result.py assemble` 一键装配校验）**，6–12 步内高保真交付。

```sh
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
```

核心调度、布局、结构、表格、引文定位与校验全标准库（禁用字节码，零联网）；可选 `pymupdf`（主后端）、`pdfplumber`/Poppler（后备）、`Pillow`/`NumPy`/Tesseract（扫描 OCR）。分任务细则与方法见 `references/task-playbooks.md`、`references/output-contract.md`、`references/methodology-and-benchmarks.md`。

---

## 第一步：盘点输入、早期检查点与确定性解析（2 条命令）

先读 `/input/task.md` 与 `/input/case.json`（锁定精确 `case_id`、范围、指定页码与 `output_contract`），再运行：

```sh
python3 "$SKILL_DIR/scripts/validate_result.py" init --case /input/case.json --input /input --output /app/output
python3 "$SKILL_DIR/scripts/parse_pdf.py" --input /input/<paper.pdf> --output /app/work/parsed/<stem> --ocr auto --ocr-lang auto
```

多份 PDF 分别解析至 `/app/work/parsed/<stem>` 独立空目录；限定页码加 `--first-page`/`--last-page`（始终保留原 PDF 物理页码）。自动完成：
1. **多栏与自然段恢复**：XY-cut / 跨栏分块、通栏标题与表界识别、跨栏跨页续段 `continuations`、去连字符合段（`structured_paper.json` / `clean_paper.md`），同时完整保留逐字原生层 `document.json`（绝不因检表删除正文块）。
2. **三线表/合并表/续表 + 格槽守恒校验**：融合 PyMuPDF、Booktabs/底纹引擎、`pdfplumber` 与无边框后备；每格输出 `header_path`（父→子表头路径）、`rowspan`/`colspan`/`source_line_ids`，并执行 **格槽守恒审计 `grid_audit`**（`expected_slots == covered_slots + pending_slots` 且无重叠）；跨页续表生成 `logical_tables`。
3. **公式、扫描 OCR 与独立自检（`qc_report.json["self_check"]`）**：基线上下标 `rich_text`/LaTeX 候选、`(cid:)`/PUA/扫描页 300 DPI 预处理+中文 OSD 自动 OCR；自动执行**逐页词召回校验（`<90%` 预警）、节号跳号检测与表槽冲突汇总**，在 stdout 与 `overview.md` 给出 `self_check_verdict`（`pass|warn|fail`）及 `recommended_actions`。

---

## 第二步：速览 `overview.md`、定点视觉核验与零转义作答

1. **先读 `overview.md`（<4 KB）**，再按任务读 `clean_paper.md` / `tables.md` / `formulas.md` / `document.json`（原始坐标 `[x0,y0,x1,y1]` 统一为旋转后可见页左上角 PDF point）。
2. **仅对高风险目标与关键页裁图核验**（至少核第 1 页、核心证据页及 `targeted_visual_review_targets` 中的合并表/格槽异常表/高风险公式/扫描页）：
   ```sh
   python3 "$SKILL_DIR/scripts/render_inspect.py" --pdf /input/<paper.pdf> \
     --parsed-dir /app/work/parsed/<stem> --page 1 --flagged-only --output /app/work/crops --dpi 240
   ```
   如需核对特定表/公式传 `--target p0002_t01`；如需精确定位引文与双层冲突运行 `find_evidence.py --document .../document.json --quote "..." --match-mode typography --text-layer both --source-pdf /input/<paper.pdf>`。
3. **五条不可违背保真红线**：
   - **唯一事实来源**：页码一律用 1-based **PDF 物理页码**（勿混印刷页码）；严禁据文件名或记忆脑补未读内容；
   - **空值严格区分**：`null`、空字符串 `""`、`"NA"`/`"-"` 与数值 `0` 绝不互换；
   - **文字层与渲染图冲突**：以可见原图为准并在 `change_records` + `uncertainty` 记录冲突，不静默改写原始提取层；
   - **图片型表/缺失表**：裁高 DPI 图逐格转录并二次核对行列合计、单位与正负号，标明 `visually_verified`；
   - **写作零转义作答**：将 `output_contract` 要求的任务回答/结构化字段写入 `/app/work/answers.txt`（支持零转义 `=== <字段名>` 多行块或 JSON，免手拼巨型 `result.json`）。

---

## 第三步：一键装配可编辑产物、`result.json` 与严格终验（1 条命令）

```sh
python3 "$SKILL_DIR/scripts/validate_result.py" assemble \
  --case /input/case.json --parsed-dir /app/work/parsed \
  --answers /app/work/answers.txt --output-dir /app/output \
  --source-pdf /input/<paper.pdf> --report /app/work/verify_report.json
```

自动把 `/app/work/parsed/` 同步至 `/app/output/parsed/`，自动填充 `case_id`、`status`（按原契约枚举映射）、多 PDF 真实 `sha256` `sources`、`sections`/`tables`/`formulas`/`references`/`uncertainty`/`change_records`/`artifacts` 并合并 `--answers`，严格遵守 `additionalProperties: false`，立即执行 `check --harness-contract`（含 `quote`→`page` 文本落盘与 `block_id`/`table_id`/`formula_id` 锚点实查）并提示任何 `unfilled_fields`。

若校验报告引文错页、缺失字段或锚点异常，修正 `answers.txt` 后重跑 `assemble` 一次即可（也可单独运行 `validate_result.py check --harness-contract`）。最终回复直陈核心结果、精确物理页码/区块定位、视觉复核结论、未核验/缺口边界及 `/app/output/` 文件清单。

---

## 状态判定与异常处理

- **`success`**：范围全覆盖且关键表/公式/页已核验无阻塞失败；**`partial`**：存在未读页、缺 OCR 扫描页、图片表未核验或局部失败，逐项标明页码与人工接管点；**`unreadable`/`refused`**：加密 PDF（退出码 `4`，不破解）或文件损坏，严禁猜答。
- 同一解析策略失败两次即切换后端（`--backend pdftotext` 或 `--ocr always`）或保留已核实部分结果。最小合成示例见 `examples/minimal_case.json` 与 `examples/minimal_output_example.json`。
