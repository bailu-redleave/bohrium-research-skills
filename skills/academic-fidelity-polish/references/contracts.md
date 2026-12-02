# 数据契约、命令行接口与审计合同（v2.0）

## 1. 预检单元文件 `units.jsonl`（由 `prepare_manuscript.py` 生成）

UTF-8 JSONL，每行一个无损偏移单元，按原文严格顺序排列。`source[start:end] == source_text` 数学恒成立，且单元间仅含原始空白。

主要字段：
- `id`: 稳定单元编号（`S001`, `S002`, ...）
- `source_ref`: 精确位置（`文件名 / 章节 / 段落 / 句号`）
- `section`: 当前所属章节标题
- `unit_type`: `heading` | `sentence` | `caption` | `list_item` | `table_row` | `table_separator` | `code_block` | `math_block` | `metadata` | `reference_entry` | `protected_block`
- `protected`: `boolean`（代码块、独立公式、YAML、表格分隔线、文献条目等默认为 `true`）
- `in_scope`: `boolean`（配合 `--sections` 标定是否在任务指定范围内）
- `language`: `en` | `zh` | `ja` | `mixed_zh_en` | `mixed_en_ja` | `mixed_cjk_en_ja` | `symbol_only`
- `start`, `end`: 在 `source.txt` 中的精确字符起止偏移
- `source`: 原文精确子串
- `facts`: 该单元的受保护事实底账（数字、复合单位、比较符、索引标识、公式、引用、交叉指向、四级论断词、否定、关系词、范围词）
- `flags`: 预检雷达发现的潜在问题（语法陷阱、术语别名、口语/宣传词、中式套话、原稿占位符）

---

## 2. 紧凑补丁 `edits-patch.jsonl`（输入给 `apply_edits.py`）

为消除长稿手抄原文导致的拼写错误与高 token 消耗，Agent 只需写出**发生修改或需标注不确定性的单元**（支持 JSONL 或 JSON 数组）。未出现在补丁中的单元由 `apply_edits.py` 自动保留原稿并写入 `action: "keep"`。

单条补丁示例：

```json
{"id":"S004","polished":"The results suggest that latency remains ≤ 8 ms [4].","categories":["grammar","formatting"],"reason":"主语 results 为复数，将 suggests 改为 suggest；统一 <= 为 ≤，保留数值、方向与 [4]。","uncertainty":""}
```

可选扩展字段：
- `merge_with`: `["S005"]` —— 将连续相邻单元合并为一个组记录（自动生成 `G004_S005` 及完整原始切片，并记录 `merged_ids`）；
- `uncertainty_type`: `"material_missing"` | `"needs_human_review"` | `"execution_error"`；
- `terms`, `sources`, `notes`, `back_translation`, `claim_check_note`；
- `allow_protected_edit`: `true`（仅当任务明确授权修改公式/代码/受保护块时使用）。

---

## 3. 规范逐句修改记录 `change-log.jsonl`

UTF-8 JSONL，每个非空行一条独立 JSON 对象，按原文顺序覆盖指定范围的全部单元（未修改单元亦须写入 `action: "keep"`）。

### 必需字段（8 项，向后兼容 v1.x）

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `id` | string | 稳定单元编号（如 `S001` 或合并组 `G004_S005`） |
| `source_ref` | string | 实际来源定位（文件/章节/段落/句号或页码） |
| `source` | string | 与原文快照完全一致的原始文本，不得预清洗 |
| `polished` | string | 完整改稿中的对应文本；`keep` 时与 `source` 完全一致 |
| `action` | string | `"edit"` 或 `"keep"` |
| `categories` | array[string] | 修改类别；`keep` 必须为 `["none"]` |
| `reason` | string | 具体可核验理由；`keep` 可为空字符串 |
| `uncertainty` | string | 待人工确认/材料缺失说明；无问题时为空字符串 |

允许的 `categories` 枚举：`grammar`、`syntax`、`spelling`、`collocation`、`punctuation`、`terminology`、`style`、`concision`、`cohesion`、`formatting`、`translation`、`none`。

可选保留字段：`terms`、`sources`、`merged_ids`、`notes`、`source_occurrence`、`target_occurrence`、`back_translation`、`claim_check_note`、`uncertainty_type`。

---

## 4. 术语表格式 `termbase.json`（支持单语与双语对齐）

顶层含 `terms` 数组，向后兼容 v1.x 单语格式并扩展双语对齐字段：

```json
{
  "terms": [
    {
      "canonical": "machine learning model",
      "aliases": ["machine-learning model", "ML-model"],
      "full_form": "machine learning",
      "abbreviation": "ML",
      "canonical_zh": "机器学习模型",
      "aliases_zh": ["机器学模型"],
      "case_sensitive": false
    }
  ]
}
```

- `canonical` 必填；其余字段按需填写。
- 仅当 `full_form` 与 `abbreviation` 均由材料确认时才检查首次出现定义（支持英文 `Full Form (ABBR)`、句首大写 `Full form (ABBR)`、复数 `Full Forms (ABBRs)` 及中英文 `中文全称（English Full Form, ABBR）` / `中文全称（ABBR）`）。**未知全称留空，严禁猜测**。
- `case_sensitive` 省略时自动判定：含大写字母的规范词（如 `Bayesian network`、`CRISPR`、`p53`）严格区分大小写；全小写英文词允许句首首字母大写。
- 审计脚本自动检测 4 类结构冲突（别名多归属、规范词互为别名、规范词多定义、缩写多全称）并报告 `termbase_conflict`；若词表误将本词条已声明的 `abbreviation` 写入 `aliases`，不触发误报而统一交由 `abbreviation_first_use` 核验。

---

## 5. 脚本命令行与退出码

### Stage 1: `scripts/prepare_manuscript.py`
```bash
python3 "<skill-dir>/scripts/prepare_manuscript.py" \
  --input "/input/manuscript.md" \
  --out-dir "/app/work" \
  [--termbase "/app/work/termbase.json"] \
  [--style journal_en|journal_zh|abstract_en|grant_zh|grant_en|rebuttal|thesis_zh|thesis_en|auto] \
  [--sections "Abstract,Introduction"]
```

### Stage 2: `scripts/apply_edits.py`
```bash
python3 "<skill-dir>/scripts/apply_edits.py" \
  --source "/app/work/source.txt" \
  --units "/app/work/units.jsonl" \
  --patches "/app/work/edits-patch.jsonl" \
  --edits-out "/app/output/change-log.jsonl" \
  --target-out "/app/output/polished.md" \
  [--overwrite]
```

### Stage 3: `scripts/fidelity_audit.py`
```bash
python3 "<skill-dir>/scripts/fidelity_audit.py" \
  --source "/app/work/source.txt" \
  --target "/app/output/polished.md" \
  --edits "/app/output/change-log.jsonl" \
  --report "/app/output/fidelity-audit.json" \
  --render-report "/app/output/change-report.md" \
  [--termbase "/app/work/termbase.json"] \
  [--mode polish|translate|bilingual] \
  [--style <profile_or_json>] \
  [--section-abbreviation-check] \
  [--strict-crossref-surface] \
  [--assemble [--overwrite]] \
  [--case "/input/case.json" --result "/app/output/result.json"] \
  --require-full-coverage \
  --strict-warnings
```

退出码约定（全脚本统一）：
- `0`：确定性检查全部通过；
- `1`：存在至少一项事实保真、术语、覆盖、合同或严格警告未通过；
- `2`：文件缺失、严格 UTF-8 解码失败、JSON/JSONL 非法、重键、受保护路径冲突或参数不可执行。

---

## 6. 确定性审计覆盖范围与人工回读边界

`fidelity_audit.py` 逐句与全文双层核验：
1. **数值与有效数字**（支持连字符范围 `10-20` → `10–20`、千分位逗号格式说明，严禁改数字/符号/精度）；
2. **复合单位测量值**（如 `mg/kg`、`mL/min`、`kJ·mol⁻¹`、`°C`/`℃`，翻译模式支持 `小时`↔`h` 等跨语种规范单位）；
3. **显式数值比较符与端点**（`<`/`<=`/`≤`/`>`/`>=`/`≥`/`!=`/`≠`/`≈`，免疫 HTML 标签误报，识别括号内比较、反向翻转及比较符丢失）；
4. **科学索引标识**（`CO2`/`CO₂`、`PM2.5`、`IL-6`、`p53`、`SARS-CoV-2`）；
5. **公式与受保护块**（智能区分数学 `$x=y$` 与货币 `$50 ... $80`；保护代码块、行内代码、URL、DOI 与 Bohr 媒体标记）；
6. **有序引用与交叉指向**（编号、LaTeX 含注记、Bohr、作者-年份引文；图表公式章节规范 ID，如 `Fig. 2a` ↔ `Figure 2a` ↔ `图 2a` 同源而 `Fig. 2a` ≠ `Fig. 2b`）；
7. **四级论断强度、否定、因果/方向与范围词**（跨句错位检测 + 具体漂移标签 `epistemic_upgrade` / `hedge_loss` / `causal_upgrade` / `negation_shift` 等）；
8. **术语表、缩写首现与风格一致性**；
9. **平台合同核验**（`case_id` 值与 JSON 类型、全部声明顶层字段、禁用额外字段、`type`/`enum`/嵌套 `required` 约束及输出文件路径存在性）。

**必须保持人工式回读的边界**：中文汉字数词、复杂代词指代、跨句省略条件、隐含逻辑推理、科学事实真伪与风格微调均超出确定性正则边界，因此 `status: "pass"` 仅证明客观文本守恒通过，不能替代通道 B 语义回读。

---

## 7. 平台结果文件 `result.json`

严格遵循 `/input/case.json` 的 `output_contract`：
- 保留原 `case_id` 及所有声明字段（包括 schema 中可选字段）；
- 合同要求内嵌正文时同时内嵌并写出独立可编辑文件；要求文件路径时确保路径真实存在；
- 三类边界严格分流记录为 `material_missing`、`needs_human_review`、`execution_error`（合同另有枚举时沿用原枚举，并在说明字段写清区分与影响范围）。
