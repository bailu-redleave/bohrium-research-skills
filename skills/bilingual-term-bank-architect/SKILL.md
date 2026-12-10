---
name: bilingual-term-bank-architect
description: "Bilingual domain terminology bank engine for Chinese/English scientific writing (challenge-4ca18f1d, writing25-input@1.0). Supports build, audit, and maintain modes; emits all 7 contract files (terms.json, pending.json, sources.json, evidence.json, changes.json, run-log.json, summary.md); enforces verbatim excerpt quote grounding (no editor paraphrases), support_type validation, existing term_id preservation with before/after change tracking, honest pending routing without padding to hit target counts, and standalone verify_term_bank.py."
---

# 科研写作｜专业领域中英术语库建设引擎 (`bilingual-term-bank-architect` v1.0.0)

围绕指定学科与子领域，按 `build`（建新表）/ `audit`（核对旧表）/ `maintain`（执行变更请求）三种模式构建并维护可回查的中英专业术语库——严格交付 7 份契约文件（`terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`），保证每条收录术语均有逐字原文证据支撑，证据不足或争议条目诚实转入 `pending.json` 绝不凑数编造。

## 快速两步工作流

### 第一步：读取 `input.json`、来源摘录、旧表与变更请求 (`init`)

```bash
python3 /skills/weekly-skill/scripts/term_bank_engine.py init   --case /input/input.json   --input /input   --work /app/work   --output /app/output
```

阅读 `/app/work/corpus-digest.md`。核对 `mode`、`domain`/`subfield`、`scope`、`target_term_count`（允许说明原因后不足，绝不为凑数编造）、`source_index`、`existing_library`（`audit`/`maintain` 模式尽量保留原有 `term_id`）及 `change_requests`。

### 第二步：编制术语库规格并生成 7 份契约文件 (`build`)

更新 `/app/work/termbank-spec.starter.json` -> `/app/work/termbank-spec.json`：
- **`sources[]`**: 完整保留文献元数据、稳定 `source_id`/`work_id`、语言、实际阅读范围（如仅读摘要/关键词须如实注明）与有限逐字原文 `excerpts[]`（含 `excerpt_id`、`quote`、`locator`）。
- **`evidence[]`**: 每条包含 `evidence_id`、`term_id`、`source_id`、`excerpt_id`、**逐字原文 `quote`**（绝不把编者转述放入 `quote`！）、`locator`、`support_type`（仅限 `term_usage` / `definition` / `bilingual_mapping`）与 `concept_note`。
- **`terms[]`**（`status="collected"`）与 **`pending[]`**（`status="pending"`）：每条均须含 10 个规范字段（`term_id`、`zh`、`en`、`subfield`、`definition`、`usage_boundary`、`aliases`、`evidence_ids`、`status`、`status_reason`）。仅出现关键词而无定义证据或存在冲突的条目必须转入 `pending[]`。
- **`changes[]`**: `audit`/`maintain` 模式下逐条记录新增、修正、合并（标明旧 ID 去向）或转待补证的 `before`/`after` 与 `reason`；即使无待补证或无变更也保留空数组文件。

运行严格核验并生成完整交付包：

```bash
python3 /skills/weekly-skill/scripts/term_bank_engine.py build   --spec /app/work/termbank-spec.json   --case /input/input.json   --input /input   --work /app/work   --output /app/output   --strict
```

修复所有 `--strict` 报错直至 `validation.json` 为 `PASS`。

## 四条不可违背的术语库建设红线

1. **逐字原文证据零转述**：`evidence.json` 的 `quote` 必须与来源原文摘录逐字匹配（`snap_quote_5level`），严禁把编者释义充当原文引文。
2. **宁缺毋滥、绝不凑数**：仅关键词共现不代表定义已核实；证据不足或有争议的条目必须入 `pending.json` 并写明缺口原因。
3. **旧表 `term_id` 谱系可追踪**：`audit`/`maintain` 保留原 `term_id`，合并或修正均在 `changes.json` 记录 `before`/`after` 与去向。
4. **7 份契约文件齐备且离线诚实**：完整交付 7 份 UTF-8 文件及 `verify_term_bank.py`，`run-log.json` 如实声明离线状态且不把 `status=collected` 冒充第三方评审结论。
