# 输出格式与最小接口示例

本文件规定 Skill 的中间数据、最终文件和核验口径。示例均为**合成接口示例，不是平台正式案例结果，也不代表任何真实论文结论**。原任务的 `output_contract` 始终优先。

## 1. 原文单位 `units.jsonl` 与候选术语 `candidate_terms.json`

`units.jsonl` 每行一个 UTF-8 JSON 对象。普通正文与图注按句拆分（自动保护 `$...$`/`$$...$$` 数学公式与 URL 内句点），标题、公式、表格或参考条目作为单个单位。主要字段如下：

| 字段 | 类型 | 含义 |
|---|---|---|
| `unit_id` | string | 全局唯一句级 ID，如 `P0007-S02` |
| `paragraph_id` | string | 段落 ID，如 `P0007`；同段句子共用该 ID |
| `sentence_index` | integer | 段内句序，从 1 开始 |
| `pages` | integer array | PDF 输入为物理页码；纯文本输入为换页符划分的逻辑页码，跨页段可有多个页码 |
| `source_type` | string | `pdf` 或 `text`，决定页码定位口径 |
| `section` | string | 最近识别到的章节候选；未知时为 `Unknown` |
| `kind` | string | `title`、`heading`、`body`、`caption`、`table`、`formula`、`reference`、`running_header`、`page_footer` 或 `other` |
| `source` | string | 用于翻译的规范化原文，不含目标语言译文 |
| `normalization` | string array | 断词、跨栏/跨页合并、OCR、表格提取等记录；无则为空数组 |
| `bbox` | number array (可选) | PDF 版面提取时的区块坐标 `[x0, y0, x1, y1]` |
| `status` | string | 提取后固定为 `pending` |
| `target` | string | 提取后为空字符串 |
| `term_ids` | string array | 提取后为空数组 |
| `translation_note` | string | 提取后为空字符串 |
| `relation_checked` | boolean | 提取后为 `false` |
| `uncertainty` | string | 未决问题；无则为空字符串 |
| `exclusion_reason` | string | 排除理由；未排除则为空字符串 |

同目录同时产出：
- `pages.json`：逐页文本、字符数、嵌入图像与表格计数；
- `candidate_terms.json`：自动抽取的缩写定义（`acronyms`）与跨区域高频短语（`cross_section_terms`），用于辅助快速建立 `glossary.csv`；
- `manifest.json`：输入 SHA-256、实际使用的后端（`pymupdf_structured` / `pdftotext_bbox` / `pdftotext` / `utf8_text`）、`empty_pages`、`ocr_candidate_pages`、`visual_inspection_pages`、`status`、`exit_code` 与 `handoff`。

无可用文字时提取脚本返回 2；缺失输入、解析失败或参数错误返回 3；分段覆盖校验失败返回 4。

## 2. 译文 `translation.jsonl`

从范围内原文单位复制而来，每行仍对应一个 `unit_id`。不得更改 `unit_id`、`paragraph_id`、`pages`、`source_type` 或 `source`。

允许的状态：

| 状态 | 使用条件 | 必需说明 |
|---|---|---|
| `translated` | 已完整翻译 | 非空 `target`、非空 `translation_note` |
| `preserved` | 公式、参考条目等按任务要求原样保留 | `target` 必须与 `source` 完全相同，并说明保留依据 |
| `uncertain` | 已给译文但存在真实未决问题 | 非空 `uncertainty`，且 `target` 含 `⟦UNCERTAIN: 具体原因⟧` |
| `untranslated` | 当前无法翻译 | `target` 含 `⟦UNTRANSLATED: 具体原因⟧`，并说明人工接管位置 |
| `excluded` | 页眉页脚或任务明确排除的内容 | 非空 `exclusion_reason`；不得用于逃避范围内难译内容 |
| `pending` | 尚未处理 | 最终交付前必须处理；仅用于中间保存 |

`translation_note` 应给出可检查的译法依据，例如“采用术语 T003；保留 only if 的必要条件；which 回指上一名词短语”。`relation_checked` 只有在实际复核否定、限定、因果、让步、条件和情态后才可设为 `true`。

## 3. 术语表 `glossary.csv`

UTF-8 CSV，表头为：

```csv
term_id,source,target,source_variants,forbidden_targets,basis
```

- `term_id`：稳定唯一，如 `T001`；
- `source`：原文首选术语；
- `target`：全篇锁定译名，区分大小写；
- `source_variants`：原文复数、缩写或拼写变体，以 `|` 分隔；
- `forbidden_targets`：禁用的旧译名或误译，以 `|` 分隔；
- `basis`：用户术语表、原文定义位置或权威来源。

修改 `target` 后运行 `translation_workflow.py sync-glossary --backfill`，可自动替换译文中的 `forbidden_targets`、更新 `term_ids` 并写入 `change_records.jsonl`。

## 4. 自动审计口径 `audit_translation.py`

1. **结构与定位**：单位缺失、重复、未知 ID 及 `paragraph_id`/`pages`/`source_type`/`source` 被改动（错误）；
2. **状态与标记**：空译文、未决标记与终态冲突、`preserved` 被篡改（错误）；
3. **要素保留（错误）**：
   - `number_mismatch`：整数、千分位小数（`1,200.75`）、科学计数法与百分比；
   - `unit_mismatch`：数值与单位配对（支持英文 SI 单位及 `分钟`/`小时`/`毫克`/`微克`/`毫升` 等明确中文单位换回标准符号核对）；
   - `comparator_mismatch`：显式比较符与不等关系（`≤`/`≥`/`<`/`>`/`±` 及 `不超过`/`至少`/`大于` 等定量比较表达）；
   - `citation_mismatch`：方括号数字引用（支持全角符号与范围展开，如 `[2, 4–6]` 等价于 `［2，4—6］` 或 `[2, 4, 5, 6]`）；
   - `label_mismatch`：图、表、公式、方案、算法编号（支持连续区间 `Figures 2–4` 展开与分图列表 `Fig. 1a,b` 展开，区分 `S` 补充编号并核对出现次数）；
   - `equation_number_mismatch`、`doi_mismatch`、`url_mismatch`、`math_mismatch`；
4. **术语一致性（错误）**：命中源术语或变体时必须包含 `term_id`、出现锁定 `target` 且不含 `forbidden_targets`，并输出跨区一致率 `section_term_consistency`；
5. **逻辑关系与高风险提示**：缺失 `relation_checked` 报错误；缺失作者年份引用、强否定词对应缺失（`negation_cue_missing`）、排他条件对应缺失（`condition_cue_missing`）及高密度指代报警告，并汇总入 `human_review_checklist`。

发现错误退出码为 1；开启 `--require-complete` 且存在 `pending`/`untranslated`/`uncertain` 时退出码为 2。指标无适用要素时为 `null`。

## 5. 双语渲染 `render_bilingual.py` 与问答附件 `--qa-json`

渲染时强校验 `audit.json` 的 `input_sha256`；传入 `--qa-json`（格式见 `assets/qa-template.json`）时强校验每条证据的 `unit_id` 与逐字 `quote` 均真实存在。输出包含可复核指标、术语表、问题回答与原文证据（可选）、**段落级连贯对照 + 句级溯源依据表**以及**高风险复核清单**。

## 6. 最小合成接口示例

**输入（合成文本，非正式案例）：**

```text
Abstract

The demo device retains 95% of its capacity after 10 cycles when latency <= 8 ms, but only if the temperature remains at 25 °C [1].
```

**调用流程：**

```sh
python "$SKILL_DIR/scripts/prepare_source.py" --source "/app/work/synthetic.txt" --out "/app/work/source"
```

建立 `glossary.csv`（含 `T001,capacity retention,容量保持率,capacity,,synthetic`），初始化 `translation.jsonl` 并生成批次 `make-batches`，翻译后通过 `apply-batch` 落盘，随后执行 `audit_translation.py --require-complete`、`render_bilingual.py` 与 `translation_workflow.py check-contract`。

**示意译文行（合成）：**

```json
{"unit_id":"P0002-S01","paragraph_id":"P0002","sentence_index":1,"pages":[1],"source_type":"text","section":"Abstract","kind":"body","source":"The demo device retains 95% of its capacity after 10 cycles when latency <= 8 ms, but only if the temperature remains at 25 °C [1].","normalization":[],"status":"translated","target":"该演示器件在延迟不超过 8 ms 且经历 10 次循环后仍保持其容量的 95%，但仅当温度维持在 25 °C 时成立 [1]。","term_ids":[],"translation_note":"直译；保留 <= 8 ms（不超过 8 ms）、but 转折与 only if 必要条件；数字、单位和引用 [1] 原样保留。","relation_checked":true,"uncertainty":"","exclusion_reason":""}
```
