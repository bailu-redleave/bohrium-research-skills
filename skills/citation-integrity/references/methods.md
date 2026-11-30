# 判定规则与追溯字段

## 1. 规范化只用于比较，不改写来源原值

- DOI：去除 `doi:` 或 DOI 解析器前缀，去除末尾标点，转为小写；提取结果仍须符合 `10.\d{4,9}/...`。原 DOI 字符串保存在原始记录中。
- 题名：Unicode NFKC、去除 BibTeX 控制序列和外围花括号、忽略大小写、空白与标点。规范化题名只用于候选匹配。
- 作者：保留原始姓名边界和顺序；第一作者相同不能单独证明作品相同。团体作者不得按个人姓名猜测拆分。
- 年份：区分 `issued`、`published-print`、`published-online` 和预印本年份。只有字段含义明确时才比较为同一属性。

## 2. 去重决策

脚本输出的 `automatic_clusters` 只包含簇内每一对记录都独立满足保守自动规则且没有任何内部冲突的记录簇；`review_candidates` 必须结合来源复核。只要连通簇内任意一对记录存在冲突或未独立核验，`review_clusters` 就把整个簇标为 `needs_review`，不允许缺失字段或传递连通关系桥接不同作品。自动规则并不替代任务对“版本是否算同一文献”的定义。

| 情况 | 默认决策 |
|---|---|
| DOI 相同，题名相容，无关键字段冲突 | 可合并，规则 `exact_doi_title_consistent` |
| 题名完全相同、年份相同、第一作者相同，且无关键字段冲突 | 可合并，规则 `exact_title_year_first_author` |
| DOI 相同但题名明显冲突 | `needs_review`，报告元数据冲突 |
| 题名模糊相似，或题名相同但年份/作者不完整 | `needs_review` |
| 预印本与正式版 | 有明确关系证据后按任务定义处理；保留两个标识符 |
| 会议版与扩展期刊版 | 默认保持独立，除非任务且来源明确支持合并 |
| 只有作者、年份或期刊相同 | 保持独立，不生成合并结论 |

合并后保留所有成员 source_id、原始快照哈希、运行内 record_id、原 key、原编号、来源路径与原始字段。任何无法一致解释的关键字段放入 `conflicts`，不静默覆盖。

## 3. 论断—引用匹配

`claim_support` 的含义：

- `supported`：所读证据直接覆盖论断的主体、谓词、条件、方向与关键数量；没有未解释的核心外推。
- `partially_supported`：来源只覆盖论断的一部分，或适用对象、条件、指标范围更窄；应缩小表述、补充引用或标记限制。
- `unsupported`：已读来源实际给出不同或相反结论，或与论断无关；必须移除、替换或改正，并保留修改理由。
- `indeterminate`：现有材料不足以判断；记录缺少的是全文、相关段落、元数据还是作品身份。
- `not_applicable`：仅用于无需文献支持的作者自身结果或契约明确不要求溯源的内容，不用于逃避引用核验。

`metadata_status` 建议区分 `verified`、`field_conflict`、`not_found`、`unresolved` 和 `not_checked`。`not_found` 仅表示本次实际检索范围未找到确切记录，不等于证明虚构。

证据定位使用真实且可打开的信息：本地文件路径加页码/章节/段落，出版者或索引 URL，DOI，实际查询词与检索日期。短引文只摘录支持判断所需内容；不能把模型概括伪装成原文引文。

## 4. 修改记录

每条记录至少包含：

```json
{
  "change_id": "chg-0001",
  "locator": "manuscript.md:paragraph 12",
  "before": "原片段",
  "after": "新片段",
  "action": "insert_citation | merge_record | renumber | metadata_fix | format | other",
  "reason": "具体科学或格式原因",
  "work_id": "work-...",
  "source_id": "source-...",
  "verification": "fulltext | abstract | metadata_only | provided_material | not_checked"
}
```

纯格式批量修改可使用一条范围明确的组记录，但必须列出影响范围和映射表。编号联动以 `number_map.json` 为准，去重以 `dedup_report.json` 为准，论断支持以 `citation_map.json` 为准。

## 5. `result.json` 的通用追溯内容

以下结构仅说明语义；实际键名、层级和类型服从案例 `output_contract`：

```json
{
  "case_id": "实际案例标识",
  "status": "complete | partial | failed",
  "artifacts": [
    {"path": "manuscript.md", "role": "edited_manuscript"},
    {"path": "references.bib", "role": "synchronized_library"},
    {"path": "citation_map.json", "role": "claim_source_map"},
    {"path": "dedup_report.json", "role": "deduplication_evidence"},
    {"path": "changes.json", "role": "change_log"},
    {"path": "audit_final.json", "role": "final_audit"}
  ],
  "sources": [
    {"source_id": "source-1", "locator": "实际文件/页码或真实 URL", "used_for": "对应字段或论断"}
  ],
  "uncertainties": [
    {"item": "具体条目或论断", "reason": "缺失/冲突/失败", "effect": "影响范围", "needs_human": true}
  ],
  "change_records": "changes.json"
}
```

`complete` 不表示“每篇文献都经过互联网全文核验”，而表示案例要求的范围已完成且所述证据层级真实。任务未要求外部核验时，应如实记录使用的材料，不扩大工作范围。

## 6. 常见失败与处理

| 失败 | 处理 |
|---|---|
| 文献库缺字段 | 保留缺失，查实际来源；未确认则列入不确定性 |
| BibTeX 重复字段、身份字段宏或 `#` 拼接 | 重复字段报错，本地已定义宏与拼接展开，未解析字段保留原值并核验 |
| DOI 无法解析 | 检查 DOI 字符串，再用完整题名与作者检索；记录实际失败，不宣布不存在 |
| 题名或 DOI 指向不同作品 | 标记身份冲突，保留原记录，不自动替换 |
| 编号悬空或重复 | 停止自动重编号，先修复身份和引用映射 |
| 稿件格式不支持 | 用声明的工具建立工作副本；若不能生成要求的可编辑成品，交付部分结果并说明 |
| PDF 无文本层 | 使用声明的 OCR/渲染工具并核对页码；OCR 未确认内容不作为精确数值证据 |
| Office 预览不可用 | 保留可编辑成品，记录 `preview_unavailable`，不生成虚假预览 |
| 时间不足 | 保存已完成的稿件、文献表、映射和审计；将未完成范围逐项写入 `partial` 状态 |


## 合并已核实的重复编号

先在去重记录中写明 DOI、版本与证据，确认两个编号可指向同一条作品记录，并补齐保留条目的已核实字段。随后在原有 renumber 命令增加 `--merge-label 3=2`，表示保留旧编号 2 的条目。可重复传参。脚本按合并后的首次出现顺序写正文和文末表，压缩同一处重复引用，并在映射中保留旧编号。使用最终保留编号作为目标，避免链式映射。最后核对已合并引用的论断与实际原文范围。

## 目标样式与可编辑成品

需要格式转换时先检查实际环境中的 CSL 渲染器、Pandoc 或稿件原有排版流程，并使用题目指定的样式文件。记录实际采用的样式名称、版本或样式文件哈希。若需手工格式化，逐项核对文献类型、作者顺序、年份、卷期页、DOI 和目标规范要求的标点，在最终文末表确认。仅在输入材料或核验来源支持时补齐缺失字段。

DOCX 的脚注、尾注、图表注及引用域应使用实际可用的文档工具查看和编辑，生成要求的可编辑成品并渲染复核。记录已检查的范围，尤其是主文档可见文本审计未覆盖的区域。

同输入对照可记录每个引用点的身份错配、编号错误、未核验论断、误合并和剩余复核项，以及实际耗时。比较相同要求下的成品，并按位置列出差异和改善范围。缺少基础 Agent 运行时如实记录对照缺口。
