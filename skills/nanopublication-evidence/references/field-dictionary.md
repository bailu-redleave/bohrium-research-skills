# 字段字典与序列化约定

本模型是**内部规范化表示**，用于防止语义丢失。实际交付必须逐字段适配 `/input/case.json` 的原始 `output_contract`：合同要求的名称、类型、枚举、层级、顺序和空值规则优先。合同未要求的内部辅助字段留在 `/app/work`，不要擅自增加最终 JSON 字段。

## 1. 顶层记录

| 字段 | 类型 | 含义与约束 |
|---|---|---|
| `case_id` | string/原合同类型 | 与输入 `case_id` 完全相等，不重新生成。 |
| `status` | enum | `success`：目标全部完成且核验通过；`partial`：部分完成或材料部分不可读；`unverifiable`：因材料/读取/证据问题无法判定；`refused`：任务不允许或无法安全执行并说明原因。若合同另给枚举，使用合同值。 |
| `task_mode` | enum | `extraction`、`verification`、`qa`、`translation` 或 `knowledge_structuring`，用于解释处理路径。 |
| `sources` | array | 实际使用的来源清单；不使用的文件不伪造为元数据证据。 |
| `claims` | array | 原子断言；问答或翻译任务仍需为关键结论保留等价证据链，具体字段服从合同。 |
| `answer` | 原合同类型 | 对问题的直接回答，不代替证据字段。 |
| `translations` | array | 译文及其源段定位；证据引文仍保留源语言。 |
| `uncertainties` | array | 未报告、冲突、OCR/提取限制、范围缺口和未解决歧义；每项应给受影响 ID 与原因。 |
| `changes` | array | 实质性修复、状态变化及真实执行的验证；不是编辑日志装饰，不填未执行步骤。 |

### 1.1 “未报告”与运行失败分开

`not_reported` 是关于原文内容的判定，只能出现在完成允许范围检查后。`status=partial/unverifiable` 是运行或证据可及性状态。文件缺失、PDF 无法读取、OCR 未确认、超时和工具失败均不得写成 `not_reported`。

## 2. 来源对象 `sources[]`

| 字段 | 必需性 | 定义 |
|---|---|---|
| `source_id` | 必需 | 在本次结果内唯一且稳定，如 `src-1`；证据通过它引用来源。 |
| `file_name` | 必需 | 实际文件名，不包含虚构路径。 |
| `sha256` | PDF/文件必需 | 原始文件字节的 SHA-256，小写 64 位十六进制；不是文本或文件名哈希。 |
| `title` | 可空 | 来源自身明确报告的标题。 |
| `authors` | array/可空 | 按来源实际署名记录，不凭常识补作者。 |
| `year` | 可空 | 来源可确认的年份；版本并存时在 `version` 说明。 |
| `doi` | 可空 | 来源中实际出现或任务提供的 DOI，不猜测。 |
| `version` | 可空 | 预印本版本、正式版、补充材料版本或文件日期等可确认信息。 |

## 3. 断言对象 `claims[]`

| 字段 | 类型 | 定义 |
|---|---|---|
| `claim_id` | string | 本次结果内唯一，如 `clm-1`；修复内容时尽量保持 ID 稳定。 |
| `target_id` | string/null | 对输入问题或待核验断言的回链；抽取任务可按目标段落/图表设置。 |
| `statement` | string | 一条完整、独立、保留条件的科研断言；不是证据原文的整段复制。 |
| `subject` | object/string | 已解析主体；`label` 用无歧义名称，`source_term` 可保留原文术语。 |
| `predicate` | enum/string | 最具体的受控关系；合同词表优先。 |
| `object` | object/string | 客体、比较组或数值对象；数值时同时保留 `value`、`unit` 及必要不确定性。 |
| `qualifiers` | object/array | 人群、模型、条件、剂量、比较组、时间、环境、统计阈值等；不得遗漏会改变范围的要素。 |
| `polarity` | enum | `positive` 或 `negative`；显式否定优先放在专用字段，不创造 `does_not_*` 谓词。 |
| `modality` | enum | `asserted`、`possible`、`suggested`、`hypothesized`；若合同只需声明句，可省但不可反向强化。 |
| `evidence_status` | enum | `direct_evidence`、`inference`、`contradiction`、`not_reported`；具体判定见抽取规则。 |
| `evidence` | array | 支撑、前提或反证对象；`not_reported` 通常为空，并辅以检索范围记录。 |
| `search_scope` | object/string/null | `not_reported` 必须列出实际检查范围；读取失败不能作为已完成检索。 |
| `derivation` | object/string/null | 推论所需计算、视觉估读或跨句推理；直接证据通常为 `null`。 |
| `confidence_basis` | string/object | 可审查依据：引文是否精确匹配、语义覆盖是否完整、直接或间接、剩余歧义。不得编造概率。 |
| `uncertainties` | array | 该断言特有的限定、冲突与缺口；全局运行问题也可在顶层记录。 |

### 3.1 原子性不是字段数量

即使存在 `subject`、`predicate`、`object` 三个字段，只要 `statement` 仍包含两个独立结果或 `object` 捆绑多个可分离结论，就不是原子断言。反之，为保留一个不可拆的数值结果而使用多个数值属性，不视为非原子。

### 3.2 置信依据不是主观分数

推荐使用可复核描述，例如“同一页直接引文覆盖全部要素”“两个前提加明确除法得到推论”“图面板仅能估读，存在读数误差”。除非原任务定义了可计算评分规则，不输出 `0.97` 等主观置信度。

## 4. 证据对象 `evidence[]`

| 字段 | 类型 | 定义 |
|---|---|---|
| `evidence_id` | string | 全局唯一，如 `evd-1`；同一原文片段可被多断言复用，但位置与引文必须一致。 |
| `source_id` | string | 必须解析到 `sources` 中唯一记录。 |
| `quote` | string | 连续原文，保留原语言；验证时仅折叠空白、Unicode 规范组合和明确连字展开。 |
| `pdf_page` | integer | 1 基 PDF 物理页序号；不能用印刷页码替代。 |
| `section` | string/null | 最近的真实章节标题；未知则空，不猜。 |
| `figure` | string/null | 真实图号，如 `Figure 2`；无则空。 |
| `table` | string/null | 真实表号；数值证据需结合行列含义。 |
| `panel` | string/null | 真实面板标签，如 `b`。 |
| `extraction` | enum/string | `pdftotext`、`pdftotext-layout`、`ocr-verified` 或实际方法；帮助复核提取差异。 |
| `role` | enum/string | `support`、`premise`、`definition`、`counterevidence` 等；说明证据对目标断言的作用。 |

可选的 `printed_page`、`row`、`column`、`equation`、`paragraph`、`char_start`/`char_end` 仅在真实可确认或合同要求时使用。自动验证器以 `source_id + pdf_page + quote` 为核心，不因填写更多定位字段而放宽原文匹配。

## 5. ID、空值与去重

- ID 必须唯一、稳定、可引用；禁止用数组位置作为跨文件唯一身份。
- 合同允许空值时，`null` 表示未提供或不适用；未报告的科学内容须同时有明确状态或不确定性原因。
- 不用空字符串、空数组或 `null` 单纯“填满”必需字段；这些值必须有合同与语义依据。
- 只有主体、关系、对象和全部范围限定相同的断言才可合并；合并保留全部独立证据。
- 最终 JSON 使用 UTF-8、标准 JSON 双引号，不允许注释、尾逗号、NaN 或 Infinity。模板中的 `_comment` 仅为说明；若合同不允许额外字段，实际输出必须删除。

## 6. 合同适配检查

1. 复制原 `output_contract` 到工作记录，列出每个顶层字段及嵌套必需字段。
2. 建立“内部字段→合同字段”映射；无法映射但有语义价值的辅助信息留在工作文件。
3. 必须输出 `case_id` 和合同要求的必需字段；可选字段按合同的 required 或描述符 required=false 保留可选性；若合同禁止额外字段，最终对象不得增加通用状态字段，而应将状态放入合同指定位置。
4. 若合同是叙述性字段清单而非 JSON Schema，按文字要求构造并人工逐项核验；验证器可能对不支持形状返回合同错误，这不授权简化原合同。
5. 写出后重新读取实际 `/app/output/result.json`，再次检查字段、类型和证据，不能只验证内存中的草稿。

## 7. 索引来源与审计边界

传入 --pdf 可重算原始文件哈希并重新提取索引文本；只给 --index 时报告会明确原件未经核实。索引必须从第 1 页连续覆盖 header.page_count，字符计数须一致。引文匹配不能证明充分性、原子性、图表解读正确或任务覆盖完整，这些仍需 Agent 逐项阅读。

--normalized 用于合同字段与内部表示不同的情形；源结果按合同验证，侧文件按默认证据字段验证，二者语义对齐由人工检查。共享证据建议在顶层 evidence_records 中定义一次，并由各断言用 evidence_ids 复用；不要复制相同 evidence_id 对象造成全局重复。未知引用即使与有效引用混合也必须修复。


## 原断言核验清单与重复引文

核验题可用 `--verification-targets targets.json`，清单以数组记录输入原有的 `target_id` 和逐字 `statement`。每条主判定使用同一 ID，需展示原句时采用 `target_statement`。若需要子断言，填写 `parent_claim_id`，主判定仍须单列。同页重复引文在报告 `quote_matches` 中返回所有起点，复核上下文后可在标准化证据加入 `normalized_char_start`，取空白、NFC 和连字归一后页面文本的零基字符起点。合同禁止扩展字段时使用规范化侧文件。
