# 字段字典（npe 2.0）

规范化结果（`/app/work/result.full.json`）的全部字段。**你只需在 draft 中写标 ✍ 的字段**；其余由 `npe.py build` 计算。若任务有 `output_contract`，最终 `result.json` 以合同字段名为准（见 SKILL.md「输出合同」），规范化结果仍完整保留。

## 1. 顶层

| 字段 | 类型 | 来源 | 含义 |
|---|---|---|---|
| `case_id` | 原类型 | case.json | 与输入完全一致；draft 与 case 不一致时报错（退出码 2）。 |
| `task_mode` ✍ | enum | draft | `extraction` / `verification` / `qa` / `translation` / `knowledge_structuring`。 |
| `status` | enum | 计算 | `success`：所有断言证据已核验且无 QC error；`partial`：有 error、覆盖不完整、有空页或无断言；`undeterminable`：没有可读原文；`refused`：draft 设置了 `refused`（写原因）。 |
| `run_status` | object | 计算 | `{status, reasons[], manual_takeover[]}`；`manual_takeover` 列出需人工接管的 `claim_id: 规则`。 |
| `input` | object | 计算 | `case_file`、`source_ids`、`task_summary` ✍。 |
| `sources[]` | array | index+✍ | 见 §2。 |
| `claims[]` | array | ✍+计算 | 见 §3。 |
| `answer` ✍ | 任意 | draft | 问答/翻译/结构化任务的直接答案。 |
| `not_reported[]` ✍ | array | draft | `{item, search_scope, status:"not_reported", note}`：已查全仍未找到。 |
| `conflicts[]` ✍ | array | draft+核验 | `{description, evidence[], resolution}`；其 evidence 同样被定位核验。 |
| `uncertainties[]` | array | draft+计算 | 你的不确定项 + 自动追加的来源问题（R01–R04）。 |
| `qc_summary` | object | 计算 | `counts`（断言数、证据核验数、error/warning、置信度分布、证据类型分布）与 `issues[]`。 |
| `exports` | object | 计算 | `trig`、`jsonld`、`jsonl` 文件路径。 |
| `generated_by` | object | 计算 | 工具版本、词表版本、`created`（draft 的 `created` 或 `SOURCE_DATE_EPOCH`，保证可复现）。 |
| `coverage_complete` ✍ / `coverage_note` ✍ | bool / str | draft | 设为 false 时状态降为 partial。 |
| `status_override` ✍ | enum | draft | 只能把 success 降为 partial/undeterminable/refused，不能升级。 |
| `contract_overrides` ✍ / `field_map` ✍ / `external_vocabulary` ✍ | — | draft | 合同映射与外部词表。 |

## 2. sources[]（来源元数据）

| 字段 | 含义 |
|---|---|
| `source_id` | `src-1`…（按发现顺序稳定编号）；`src-NL` 为同一 PDF 的 `-layout` 版本（`variant_of`）。 |
| `file_name`, `sha256`, `media_type`, `page_count` | 原件身份；sha256 对原始字节计算。 |
| `extraction` | `pdftotext` / `pdftotext-layout` / `pymupdf` / `pypdf` / `+ocr` / `text:utf-8` / `html-to-text` / `no_text_layer` / `failed` / `empty_text`。 |
| `line_numbering` | `lines within PDF page`（PDF：页内行号）或 `file lines`（文本：文件行号）。 |
| `title`, `authors[]`, `year`, `doi`, `arxiv_id`, `pmid`, `version`, `venue`, `url`, `license` | 书目元数据。自动嗅探（PDF 信息字典、首页 DOI/arXiv 标记、版权年份）+ ✍ `source_overrides` 确认。 |
| `metadata_basis` | 每个字段的依据（如 `"arXiv stamp in text"`、`"agent (see agent_basis)"`）与 `agent_basis`（你写的页内位置）。 |
| `metadata_missing[]` | 仍缺的 title/authors/year/标识符。 |
| `empty_pages[]` | 无文本层页码。 |

## 3. claims[]（原子断言）

| 字段 | 来源 | 含义 / 约束 |
|---|---|---|
| `claim_id` ✍ | draft（缺省 C001…） | 案例内唯一、稳定。 |
| `target_id` ✍ | draft | 核验/问答任务中输入断言或问题的原 ID。 |
| `statement` ✍ | draft | 一句自足的原子断言，含必要条件；核验任务保留原断言原文。 |
| `claim_kind` ✍ | draft | `result`（默认）/ `method` / `background` / `hypothesis` / `interpretation` / `metadata`。 |
| `subject` ✍ | draft | `{label, source_term}`；label 为消解后的主体。 |
| `predicate` ✍ | draft | 受控词表 id（`relations.json`）；`other` 需 `predicate_note`。 |
| `object` ✍ | draft | `{label, value, unit, source_term}`；数值断言把数写进 `value`。 |
| `qualifiers` ✍ | draft | 自由键：`population`、`condition`、`comparator`、`time`、`dose`、`statistic`、`task`、`metric`、`ratio` 等。 |
| `polarity` ✍ | draft | `positive` / `negative`。 |
| `modality` ✍ | draft | `asserted` / `possible` / `suggested` / `hypothesized`。 |
| `evidence_type` ✍ | draft | `direct`（原文直接陈述）/ `indirect`（推导、图读数、多句合成）/ `none`（无支持，如 not_reported）。 |
| `derivation` ✍, `calc` ✍ | draft | indirect 的推导说明；`calc = {expression, result, tolerance?, constants?}` 由脚本重算。 |
| `verdict` ✍, `verdict_reason` ✍, `search_scope` ✍ | draft | 核验结论及依据；not_reported/undeterminable 必须写 search_scope。有 verdict 时 `confidence` 指判定的可靠程度（contradicted+已核验反证=high；not_reported+scope=medium），且不对该断言执行 Q07 数字检查。 |
| `cited_reference` ✍ | draft | 背景断言引用的文献编号，如 `[13]`。 |
| `evidence[]` | ✍+计算 | 见 §4。 |
| `confidence` | 计算 | `high`：直接证据全部核验、无 warning；`medium`：indirect / 有 warning / OCR / hypothesized / partially_supported；`low`：有 error 或无证据。不编造概率。 |
| `confidence_basis` | 计算 | 可复核的文字依据：核验了几条证据、在哪、匹配方式、QC 结果 + 你的 `confidence_note`。 |
| `qc[]` | 计算 | 本断言触发的规则（见 `qc-rules.md`）。 |
| `content_hash` | 计算 | sha256(原件哈希, 主体, 谓词, 对象, 值, 极性, 情态, 限定) 前 16 位；用于去重与跨运行比对，与时间无关。 |
| `np_uri` | 计算 | `http://purl.org/nanopub/temp/npe/<case>/<claim_id>`（未签名 nanopub 的临时命名空间约定）。 |
| `provenance` | 计算 | 断言级来源快照：title、authors、year、doi/arxiv、version、url、sha256。 |

## 4. evidence[]

| 字段 | 来源 | 含义 |
|---|---|---|
| `quote` ✍ | draft | 原文连续片段。 |
| `source_id` ✍ | draft（单来源可省） | 指向 sources。 |
| `page` ✍ | draft（可选提示） | 同一句多次出现时用于选位置。 |
| `role` ✍ | draft | `supports`（默认）/ `refutes` / `context`。 |
| `figure`, `table`, `panel`, `note` ✍ | draft/计算 | 图表定位；引文落在图注/表题/表格文本时自动填写。 |
| `evidence_id` | 计算 | `<claim_id>-E<n>`。 |
| `match` | 计算 | `exact` / `normalized` / `normalized+dehyphenated` / `not_found` / `unknown_source` / `too_short`。 |
| `page`, `page_end` | 计算 | PDF 物理页（1 起）；跨页时有 page_end。 |
| `paragraph`, `section`, `text_kind` | 计算 | 段号 `p<页>.<段>`、所在章节标题、段落类型（body / heading / figure_caption / table_caption / table_or_figure_text）。 |
| `line_start`, `line_end`, `char_start`, `char_end` | 计算 | 行号（见 line_numbering）与页内字符偏移（end 不含）。 |
| `source_text` | 计算 | 按偏移从原文取出的文本（空白折叠），供人工比对。 |
| `occurrences` | 计算 | 原文中出现次数（>1 时提示歧义）。 |
| `ocr`, `extraction` | 计算 | 是否 OCR、提取方式。 |
| `nearest` | 计算 | 未找到时最相近的 2 个原句（修复提示）。 |

## 5. 导出文件

- `nanopubs.trig`：每条断言一个 nanopublication（Head / assertion / provenance / pubinfo 四个命名图），见 `nanopub-export.md`。
- `nanopubs.jsonld`：同内容 JSON-LD 1.1 展开形式（命名图数组）。
- `claims.jsonl`：每行一条扁平断言（便于表格/数据库导入）。
