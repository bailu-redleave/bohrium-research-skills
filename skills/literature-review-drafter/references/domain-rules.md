# 证据锚定式文献综述生成规范（Domain Rules）

## 1. 筛选与全文状态分层
- `screen_status`：`included`（全文纳入）| `abstract_only_included`（仅摘要纳入，证据强度强制封顶 `limited_abstract_only`）| `excluded`（偏题排除）| `duplicate_excluded`（重复排除）。

## 2. 语料内生主题规则
- 主题名称须直接反映输入文献的方法路线、作用机制、实验对象或争议维度，禁止使用无限定词的通用模板名（`Background`、`Methods`、`Challenges`、`Future Work` 等）。
- 每个主题须列明 `supporting_source_ids[]`、`boundary_note` 与 `conflict_or_tension`。

## 3. 四级证据强度与措辞校准
| `evidence_strength` | 适用条件 | 推荐表述 | 禁用表述 |
|---|---|---|---|
| `established` | 多篇全文一致验证或高置信实证支撑 | 已有充分证据表明 | 无证据支持的外推 |
| `suggestive` | 单一或有限条件下的提示性实证 | 有提示性证据表明 / 在特定条件下显示 | 已被完全证明 / conclusively proven |
| `contested` | 语料内存在相反结论或方法互斥 | 现有文献存在分歧 / 仍有争议 | 已彻底定论 / universally confirmed |
| `limited_abstract_only` | 仅有摘要无全文核验 | 据摘要初步报告（待全文复核） | 已被完全证明 / definitively established |

## 4. 反向引用闭环
- 草稿中每一实质段落必须显式嵌入 `[EV-xx]`，且 `verify_review.py` 核验所有 `[EV-xx]` 均指向 `evidence-table.csv` 中 5 级原文对齐通过的真实条目。
