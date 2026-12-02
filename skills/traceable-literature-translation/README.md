# 阅读03｜文献翻译（`traceable-literature-translation` v2.0.0）

可追溯科研文献翻译与阅读核验 Skill，入口为 [SKILL.md](SKILL.md)，接口规范与合成示例见 [references/output-format.md](references/output-format.md)，质量门与评测模板见 [references/task-quality-gates.md](references/task-quality-gates.md) 和 [assets/evaluation-rubric.md](assets/evaluation-rubric.md)。

## 核心流程

1. `scripts/translation_workflow.py init`：盘点输入、导入用户术语表、解析 `output_contract` 并生成诚实的初始 `result.json`。
2. `scripts/prepare_source.py`：版面感知提取 PDF/文本/Markdown（优先 PyMuPDF 双栏 XY-cut + `find_tables` 表格识别 + 可选 Tesseract OCR，支持 `pdftotext -bbox-layout` 与纯文本回退），生成 `pages.json`、`units.jsonl`、`manifest.json` 和 `candidate_terms.json`。
3. `scripts/translation_workflow.py make-batches` / `apply-batch` / `sync-glossary`：按段落边界生成上下文批次，原子回写译文并自动校验 `term_ids`，支持修改术语后全篇回填与 `change_records.jsonl` 变更追踪。
4. `scripts/audit_translation.py`：核对完整度、锁定术语与禁用译法、数字与千分位小数、单位配对（含安全中文 SI 别名）、显式比较符方向（`≤`/`≥`/`<`/`>`/`±`）、引文区间、图表公式编号范围/分图列表、LaTeX 公式、跨区域术语一致率及否定/条件提示，产出 `human_review_checklist`。
5. `scripts/render_bilingual.py`：校验输入 SHA-256 与问答引文定位（`--qa-json`），生成含段落级连贯对照与句级溯源表的 `bilingual.md`。
6. `scripts/translation_workflow.py check-contract --harness-contract`：验收 `result.json` 契约完整性与状态真实性。

## 依赖与安装

- **必需**：Python 3.8+（全部核心脚本仅依赖标准库，不联网、不写 `.pyc`）。
- **推荐 PDF 后端**：`PyMuPDF`（`pip install pymupdf`）或 Poppler `pdftotext`（建议支持 `-bbox-layout`）。
- **可选扫描页 OCR**：本地 `tesseract` 在 `PATH` 中（`--ocr auto` 触发，缺失时保留 `ocr_candidate_pages` 与 `visual_inspection_pages` 供人工/视觉工具接管）。

## 验证

在 Skill 根目录运行：

```sh
python -B -m unittest discover -s tests -v
```

测试完全离线运行，覆盖双栏与表格 PDF 提取、候选术语抽取、工作流批处理与回填、比较符/单位/区间/引文审计、问答引文校验及合同验收。自动审计通过不代表语义人工认证。
