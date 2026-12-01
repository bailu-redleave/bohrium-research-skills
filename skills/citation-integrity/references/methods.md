# 判定规则、证据层级与追溯字段规范

## 1. 规范化原则（仅用于比较，绝不破坏原始记录）

- **DOI：** 剥离 `doi:`、`https://doi.org/` 等前缀及末尾多余标点或未配对括号，转小写，须匹配 `10.\d{4,9}/...`。原始字符串完整保留在 `fields.doi`。
- **arXiv ID：** 从 `eprint`、`arxiv`、`10.48550/arXiv.*`、`arxiv.org/abs/*` 提取无版本号标识（如 `2301.12345`），以便将 v1/v2 与正式版关联。
- **题名：** 解码常见 LaTeX 变音符号（如 `{\"u}`→`ü`），NFKC 规范化并折叠拉丁变音符号用于比较；比较时同时计算字符相似度、词袋 Jaccard 与子串包含（识别副标题增删）。
- **作者：** 识别团体作者（保留整体，绝不拆成个人姓/名）、中文姓名（保留完整姓名，仅在双语候选发现时借用姓氏拼音映射）、拉丁姓氏前缀（`van der`、`de la` 等）及名字首字母；**同姓不同名（如 `Zhang, Wei` vs `Zhang, Wen`）显式判定为不兼容**，防止误合并。
- **页码：** 规范化破折号（`-`/`–`/`—`）并展开简写末页（如 `1234-40`→`1234-1240`），区分起止页与单页定位。

## 2. 多信号去重证据层级（收得净）

脚本对所有记录两两计算可解释信号，并对自动归并簇强制执行**团簇校验（Clique Verification）**——簇内任意一对记录都必须独立满足无冲突的自动规则，禁止通过缺失字段或传递链条把两篇不同论文错误桥接。

| 场景 / 规则代码 | 默认决策 | 处置要求 |
|---|---|---|
| `exact_doi_title_consistent` | `auto_merge` | 同规范化 DOI、题名相容、无字段冲突；可自动归并 |
| `exact_arxiv_consistent` / `exact_pmid_consistent` | `auto_merge` | 同 arXiv ID 或 PMID、题名相容、无关键冲突；可自动归并 |
| `exact_title_year_first_author` | `auto_merge` | 完全同题名 + 同年 + 第一作者姓名/首字母相容 + 无字段冲突 |
| `bilingual_same_doi` / `bilingual_vol_page_pinyin_match` | `needs_review` | 中英文双语重复候选；核实为同一篇后按目标语言设为主条目，并在 `alternate_titles` 保留另一语种题名 |
| `preprint_vs_published_same_arxiv` / `preprint_vs_published_title_author` | `needs_review` | 预印本与正式版候选；若内容一致且符合任务口径，以正式发表版为主条目，同时保留 `preprint_dois` 与 `arxiv_id` |
| `conference_vs_journal_candidate` | `needs_review` | 会议版与期刊扩展版；**默认保持独立**（扩展版常含新实验或修正结论），仅在任务及原文确认等价时合并 |
| `exact_doi_but_title_conflict` / `exact_doi_but_metadata_conflict` | `needs_review` | 元数据冲突（可能错贴 DOI）；严禁凭直觉覆盖，必须核验原文或出版者记录并写入 `conflicts` |
| 同作者 + 同年 + 不同题名 | 保持独立 | 严禁合并；若为著者—出版年制，按 `2020a`/`2020b` 消歧 |

合并后的规范条目必须记录：`work_id`、`primary_source_id`、`member_record_ids`、`member_source_ids`、`member_keys`、`preserved_identifiers`（同时保留正式 DOI、预印本 DOI、arXiv ID、PMID）、`alternate_titles`、`field_provenance` 与 `conflicts`。

## 3. 论断—引用支持判定（挂得对 · 对得上）

### 放置原则（挂得对）
1. **就近分句挂接：** 引用必须紧贴其实际支撑的那个分句或句子，严禁把整段 3–5 个不同论断的文献堆在段末（`paragraph_end_citation_dump`）。
2. **一句多引与多句一引：** 一句包含多个独立来源时分别挂在对应分句后，或在保持原意下拆句；并列多引仅保留各自提供必要证据的来源；多句共用一个来源时需确认每句均被该来源覆盖。
3. **区分作者自有结果与外部依据：** 作者本实验得到的数据、图表与结论不挂外部引用（除非任务明确要求溯源至案例实验底稿）。
4. **图表注引文：** 图表注中出现引用时，确认正文对应分析句也正确挂接且编号同步。

### 支持度枚举（`claim_support`）
- `supported`：已读证据（`fulltext`、`provided_material` 或完全覆盖该论断的 `abstract`）直接支撑论断的主体、谓词、条件、数值与方向，无未声明的核心外推。
- `partially_supported`：来源仅覆盖部分论断，或研究对象、实验条件、指标口径更窄；应按任务授权收窄措辞、补引其他来源或在 `uncertainties` 标明差距。
- `unsupported`：已读原文给出相反结论、不同数值或与该论断无关；必须移除、替换或更正并记录修改原因。
- `indeterminate`：现有材料不足以判断（如仅有元数据、缺全文或 PDF 为未 OCR 扫描件）；说明具体缺口，不得猜成 `supported`。
- `not_applicable`：仅用于无需外部文献支撑的作者自有结果或契约不要求溯源的内容。

### 证据层级枚举（`evidence_level`）
`fulltext` > `provided_material` > `abstract` > `metadata_only` > `not_checked`。
- **防夸大硬规则：** `evidence_level` 为 `metadata_only` 或 `not_checked` 时，`claim_support` **严禁**设为 `supported`（脚本终审自动拦截）。
- **防张冠李戴硬规则：** `citation_map.json` 中每条记录的 `source_id` 必须真实归属于该处引文所指的文末条目或文献键（脚本终审自动拦截错换 `source_id`）。

### 元数据状态（`metadata_status`）
- `verified`：已通过出版者/Crossref/本地 PDF 原文核实关键字段一致。
- `field_conflict`：条目存在但卷期页/年份/作者等与权威记录存在差异。
- `doi_title_mismatch`：DOI 可解析但指向另一篇文献（典型编造或错贴 DOI）。
- `retracted_warning`：权威记录提示该文献已被撤稿，必须提醒作者谨慎评估是否移除。
- `not_found`：在本次实际查询范围未检出；**不等于证明文献虚构**，需结合人工或更多数据库复核。
- `unresolved` / `not_checked`：网络受限或任务未要求在线核验。

## 4. 修改记录规范（`changes.json`）

每条可回溯改动记录须包含：

```json
{
  "change_id": "chg-0001",
  "locator": "manuscript.md:line 18",
  "action": "insert_citation | move_citation | remove_citation | merge_record | renumber | metadata_fix | format | other",
  "before": "原文本片段",
  "after": "修改后片段",
  "reason": "具体科学依据或格式规范条款",
  "work_id": "work-r0001",
  "source_id": "src-a1b2c3d4e5f6",
  "verification": "fulltext | provided_material | abstract | metadata_only | not_checked"
}
```

大批量统一重编号或格式转换可引用 `number_map.json` 与 `dedup_report.json` 中的明细列表，确保每处变化都可逆还原。

## 5. `result.json` 通用语义（服从案例 `output_contract`）

若案例给定 `output_contract`，**原合同的字段名、嵌套结构、类型与枚举具有最高优先级**；在允许扩展或无显式字段名时，采用如下清晰结构：
- `case_id`：与 `case.json` 完全一致（同类型、同值）
- `status`：`complete`（合同范围全部完成且检验通过）| `partial`（主产物已交付但存在材料缺口或未核验项）| `failed`（主产物无法生成，附已保存证据与失败原因）
- `artifacts`：所有交付文件路径与角色（位于 `output_root` 内且非空）
- `sources`：实际核对过的文件页码/行号或查询 URL
- `uncertainties`：明确区分「材料缺失」「冲突/证据不足」「工具限制」
- `change_records`：指向 `changes.json` 或内嵌改动列表
