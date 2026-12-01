# 结果、证据与交付合同规范

实际 `/input/case.json` 中的 `output_contract` **始终具有最高优先级**：字段名、层级嵌套、必填键、状态枚举及 `additionalProperties` 约束均严格按原合同执行。本文档规定后备结构与证据锚定标准。

## 1. 交付文件与 JSON 严格性

- 主结果写入 `/app/output/result.json`，必须是 UTF-8、无注释、无重复键、无 `NaN`/`Infinity` 的严格 JSON。
- 交付所引用的解析文件或可编辑产物（Markdown/JSON/CSV/HTML 等）必须真实存在于 `/app/output` 内，并使用相对于 `/app/output` 的路径（禁止路径越界）。
- 数组为空仅表示“经检查确认无此项”；未执行检查或无法判断必须写入 `uncertainty`，不得用空数组掩盖。

## 2. 后备结果结构（原合同未规定时使用）

```json
{
  "case_id": "<来自 case.json 的精确标识>",
  "status": "success | partial | unreadable | refused",
  "result": {
    "answer": "<按 task.md 组织的答案、结构化提取、翻译或知识表示>"
  },
  "sources": [
    {
      "pdf": "<实际文件名.pdf>",
      "sha256": "<原 PDF 的 SHA-256>",
      "page": 1,
      "block_id": "p0001_b003",
      "line_id": "p0001_b003_l01",
      "bbox": [45.0, 212.6, 222.9, 275.8],
      "quote": "<逐字原文引文>",
      "source_type": "pdf_text_layer | ocr | rendered_page",
      "verification": "verified_text | visually_verified | unverified_candidate"
    }
  ],
  "uncertainty": [
    {
      "item": "<具体未报告、冲突或未确认项>",
      "reason": "unreported | material_conflict | ocr_low_confidence | unreadable_region | tool_unavailable",
      "pages": [2],
      "effect": "<对最终结论的实际影响与人工接管建议>"
    }
  ],
  "artifacts": [
    {
      "path": "parsed/document.json",
      "kind": "structured_extraction",
      "sha256": "<输出文件 SHA-256>"
    }
  ],
  "change_records": [
    {
      "target": "<区块/表格/公式/文件>",
      "operation": "ocr | reading_order_reconstruction | booktabs_table_parse | cross_page_table_merge | script_reconstruction | latex_transcription | visual_correction",
      "detail": "<简明可审计变更说明>"
    }
  ]
}
```

若原合同要求顶层键（如 `answer`、`tables`、`sections`），直接置顶层，不额外包入 `result`；若合同设置 `additionalProperties: false`，将通用审计信息保存于独立侧文件（如 `/app/output/audit_notes.json`），保持 `result.json` 字段形状严格合规。

## 3. 证据粒度标准

- **页码**：一律使用 1-based **PDF 物理页码**（`pdf_page` / `page`），不与印刷页码混淆。
- **坐标**：`[x0, y0, x1, y1]`，PDF point，采用应用旋转后的可见页面左上角坐标系（`displayed_page_top_left`）；纯目视补充且无可靠坐标时省略 `bbox`，不得编造。
- **原文引文**：`quote` 必须逐字支持对应结论；翻译任务也须以原文为证据引文。推断或综合概括须明确标为推断。
- **表格证据**：附 `table_id`、`row`、`column`（均 1-based）及 `source_line_ids`；跨页续表行注明所在 `page` 与 `source_table_id`。
- **公式证据**：附 `formula_id`、`source_line_id`、原文 `equation_number`（若原文可见），区分原始字符 `text` 与转写候选 `latex_candidate`。
- **OCR / 双层冲突证据**：标明 `source_type: "ocr"` 与置信度；若原生层与 OCR 层冲突，报告双层差异并以渲染原页裁定。

## 4. 最小合成样例

完整最小输入与示意输出见（均为合成接口示意，非正式案例结果）：
- [../examples/minimal_case.json](../examples/minimal_case.json)
- [../examples/minimal_output_example.json](../examples/minimal_output_example.json)

## 5. 写回前 4 项自查

1. 核对 `case_id` 类型与取值、`output_contract` 全部声明键及状态枚举合法性。
2. 运行 `validate_result.py check --harness-contract` 确认 JSON 严格性、文件存在性、物理页码范围、原 PDF SHA-256 及引用锚点 ID 真实存在。
3. 核对未报告项、材料冲突和不可读区域是否写入 `uncertainty`，未伪造事实。
4. 多 PDF 任务中确认每条证据均明确归属对应 PDF 文件名与 SHA-256。
