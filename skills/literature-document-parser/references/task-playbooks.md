# 分任务解析速查手册

先读 `overview.md` 判断文档版式、页质量与覆盖范围，再按任务类型执行对应检查要点。

## 1. 全文结构化解析（元数据、章节、阅读顺序、参考文献）

- 从 `document.json["paper_metadata"]` 读取标题、作者、单位、摘要、关键词、DOI 与 arXiv ID，对照 `document.md` 第 1 页确认无遗漏或错归。
- 检查 `overview.md` 中的栏数判定（`2col` / `3col`）与 `document.json["continuations"]` 中的跨栏、跨页段落续接；正文需保持原版面阅读顺序，页眉、页脚、旋转水印与行号保持分离。
- 从 `sections.json` 提取多级章节树，从 `references.json` 获取切分后的参考文献条目；若有脚注，确认 `document.json["footnotes"]` 已保留。

## 2. 复杂表格与跨页续表提取

- 优先阅读 `tables.md` 与 `tables.json`，核查每张表的 `engine`、`row_count × column_count`、`column_headers`、`has_merged_cells` 与 `footnotes`。
- **多层表头与合并单元格**：查看 `tables.json` 的 `cell_objects`（含 `colspan`、`rowspan`、`rowspan_candidate`、`interpreted_group_value`）以及 `html` 字段。原始 `null` 不得改写为空串或 `0`。
- **跨页续表**：查看 `continuation_of` 与 `document.json["logical_tables"]`（已自动去重重复表头并逐行标注 `page`、`source_table_id`、`source_line_ids`）。
- **视觉复核触发条件**：仅当出现 `table_caption_without_structure`、`table_engine_disagreement`、`has_merged_cells: true` 或 `borderless_spatial_fallback` 时，用 `render_inspect.py --target <table_id>` 裁图核对并修正。

## 3. 公式、上下标与特殊字符保真

- 阅读 `formulas.md` 对照 `Eq #`、`Raw Text`、`Reconstructed / LaTeX Candidate` 与 `Glyph Risk`。
- 正文行内上下标（如 `10^{-5}`、`CO_{2}`、`m^{2}`）已自动重建在 `document.md` 与 `line["rich_text"]` 中，同时原始未改写文本保留在 `line["text"]`。
- **视觉复核触发条件**：对 `glyph_risk` 为 `replacement_glyph`、`math_font_check` 或复杂多行分式/矩阵的目标，运行 `render_inspect.py --target <formula_id> --dpi 300` 核实每个符号后写回，不可辨认字符如实记录于 `uncertainty`。

## 4. 科研问答、信息抽取、核验与文献翻译

- 先定位直接证据，再阅读同段、相邻段及对应表格/图注上下文；用 `find_evidence.py --match-mode typography` 获取准确页码、区块 ID、行 ID 和逐字原文引文。
- 区分“原文明确陈述”、“原文未报告”与“不同图表/段落间存在冲突”；需要推算时明确标出推算依据与原数据来源。
- 翻译保留原文数值、单位、上下标、否定词、限定条件及引文编号；关键句证据给原文，不以译文冒充原文证据。

## 5. 扫描版 PDF 与乱码字体页

- 查看 `qc_report.json` 的 `page_types`、`ocr_succeeded_pages`、`ocr_failed_pages`、`ocr_unattempted_pages` 与每页 `ocr_audit["suspicious_tokens"]`。
- 当同一页同时存在原始文字层与 OCR 层（`dual_layer_diff`）时，用 `find_evidence.py --text-layer both` 检查 `layer_conflicts`，并对冲突句或高风险数字/单位调用 `render_inspect.py --page N` 目视裁定。
- 若环境缺少 Tesseract 或语言包，不可编造内容：优先渲染关键页进行视觉读取，无法覆盖的页在 `uncertainty` 中逐页说明并设状态为 `partial` 或 `unreadable`。
