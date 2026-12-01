# 科研文献知识图谱标注经验与常见陷阱指南

本指南总结多篇科研论文知识图谱构建中的高频错误与最佳实践，供人工标注者与自主 Agent 在抽取、对齐和核验阶段查阅。

## 1. 实体抽取常见陷阱（抽得准）

| 陷阱 | 错误做法 | 正确做法 |
|---|---|---|
| **常识补全实体** | 原文只写“neural network”，标注者凭常识写成 `Transformer` | 只抽取原文真实词项，确保 `canonical_name` 或 `aliases`/`surface_forms` 出现在该节点的原文短引中 |
| **概念与实例混淆** | 把论文 A 制备的“400°C 退火 NiFe-LDH 样品”标成 `scope=concept` 并与论文 B 样品合并 | 通用材料/方法类别用 `concept`；具体制备样品、特定实验批次、训练好的模型实例、数值结果一律用 `study_instance` |
| **遗漏表格与图注数值** | 只读正文段落，忽略 `tables`/`figures` 中的精确对比数据 | 借助 `corpus-digest.md` 中的 `[TABLE]`、`[FIGURE]`、`[NUM]` 标记完整抽取量化指标与条件 |
| **把指标名与数值混作一点** | 创建节点 `"Accuracy 94.2%"` | 拆分为 `Metric` 概念节点 `"Accuracy"` + `Result` 实例节点 `"94.2% (Model X on Dataset Y)"` 并用 `has_value` / `attributes` 绑定条件与单位 |

## 2. 关系抽取常见陷阱（连得对）

| 陷阱 | 错误做法 | 正确做法 |
|---|---|---|
| **把引用转述标为本文实测** | 引言中 `"Smith et al. [12] reported that X outperforms Y"` 标成 `author_result` + `direct` | 标为 `claim_type="cited_report"`、`evidence_strength="secondary"`；善用 `corpus-digest.md` 的 `[CITE]` 预警 |
| **把推测设想标为已证因果** | 讨论中 `"We hypothesize that vacancies may increase activity"` 标成 `causes` + `direct` | 标为 `claim_type="author_hypothesis"`、`evidence_strength="tentative"`，或记入 `unresolved_relation` |
| **丢失适用条件** | `outperforms` 边只写 `conditions: ""` 或忽略温度/电解液/数据集 | `conditions` 明确写清基线、指标、温度、介质或数据集划分；原文确实未提时明确写 `"所供正文未报告"` |
| **共现当关系** | 摘要同时出现方法 A 和材料 B，未经动作表述即连 `uses` | 必须确认原文短引同时支撑主体、谓词方向与客体；若仅共现不建边 |

## 3. 跨篇对齐与同名冲突常见陷阱（对得齐）

| 陷阱 | 错误做法 | 正确做法 |
|---|---|---|
| **同名缩写盲目合并** | 论文 A `SC = single crystal`、论文 B `SC = spin coating`，仅因同为 `SC` 而合并 | 核对 `extraction-hints.json` 的 `homonym_alerts` 与双篇原文，标为 `kept_distinct` 并建 `identity` 冲突 |
| **化学式/格式变体漏合并** | `CO_2` / `CO₂` / `CO2`、`ResNet-50` / `ResNet50`、单复数形成重复概念节点 | 核对 `suggest_alignments.py` 提供的 `formula_or_hyphen_variant_match` 和 `singular_plural_match` 候选，确认概念一致后 `merged` |
| **研究者姓名碰撞** | `J. Zhang`（机构 A）与 `Jian Zhang`（机构 B）仅凭姓氏和首字母合并 | 若无 ORCID/单位/合作者身份依据，绝不合并；标 `candidate_unresolved` 或 `kept_distinct` |
| **差异当矛盾或把矛盾平均化** | 两篇论文在不同温度下测得不同数值，取平均值或静默保留高值 | 保留各自来源边与属性；条件不同标明条件差异，条件相容而结论相反时建 `numeric`/`qualitative` 冲突（`both_retained`） |

## 4. 查询与交付自查要点（查得到、回得去）

1. **先定稿图谱，再跑查询**：对 `knowledge-graph.json` 做的任何微调都会改变 `graph_sha256`，修改后必须重跑 `query_graph.py`、`export_graph.py`、`validate_graph.py`、`assemble_result.py` 与 `validate_result.py`。
2. **用 `node_id` 消除同名歧义**：当 `kept_distinct` 保留了两个同名实体时，在 `query-plan.json` 中使用明确 `node_id`（或 `source_id` 限定）确保精确命中，同时可专门保留 1 个对照查询比较两个保持不同的节点（`nodes: ["p-...", "s-..."]`）。
3. **诚实报告负向边界与部分状态**：任务问及语料未报告的关系时，保留 `not_reported_in_supplied_corpus`；遇到缺失文件或损坏 PDF 时，保持 `status: "partial"` 并保留清晰 `missing_material` / `parse_failure` 记录。
