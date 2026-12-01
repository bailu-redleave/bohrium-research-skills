# 方法与判定规则（v2.0）

## 1. 来源隔离、断言归因与证据强度

来源登记以 `corpus-manifest.json` 和每篇材料自身的元数据为准。`primary-material.json`、`secondary-material.json` 只是处理顺序，不是可以互换的科学身份；3 篇及以上论文按独立 `source_id` 顺序增量处理。同一论文的 JSON、JATS XML、Markdown 或 PDF 序列化只算一个来源，不构成跨篇证据。

证据对象采用以下结构（兼容 Schema v1.0）：

```json
{
  "source_id": "实际材料中的来源ID",
  "paragraph_id": "JATS段落ID / abstract / table_id / fig_id / page-N-pM",
  "section": "材料实际给出的章节名或null",
  "locator_type": "jats_paragraph",
  "quote": "该位置中的连续逐字原文短引",
  "strength": "direct"
}
```

### 断言归因与证据强度映射（强制一致）

| `claim_type` | 语义含义 | 对应 `evidence_strength` | 判定准则 |
|---|---|---|---|
| `author_result` | 当前论文自身的实测、实验、计算或推导结果 | `direct` | 原文直接陈述本研究观察或测得的结果，不含第三方引述 |
| `author_interpretation` | 当前论文作者基于结果给出的机理分析或解释 | `direct` | 作者针对本研究数据做出的判断或解释 |
| `author_hypothesis` | 作者提出的尚未验证的设想、推测或未来工作 | `tentative` | 含 `may/might/hypothesize/speculate/future work` 等未证实表述，不得写成已成立事实 |
| `cited_report` | 当前论文转述或引用其他文献的结论 | `secondary` | 含 `et al.`、`[12]`、`previously reported` 等转述标记，只能记录“本文引述了某结论”，不得冒充本文实验证据 |

### 原文短引与文本冲突规则

- 短引须为对应段落/表格/图注中**连续、逐字可定位**的片段（仅统一 Unicode NFC 与空白），严禁使用省略号拼接两处文本。
- `prepare_fragment.py` 仅在同段内存在唯一 Unicode 标点等价子串（如 `-` 与 `–`/`−`，直引号与弯引号）时回贴原文精确子串，绝不改写或补全词句。
- 节点或边声明的每个 `source_id` 必须有对应段落的原文短引；且实体的 `canonical_name`、`aliases` 或 `surface_forms` 应在其自身短引中得到词面印证，防止常识脑补。
- 若同一 `source_id/paragraph_id` 在汇总文件与分篇文件中文本不一致，`material_index.py` 保留全部变体，并强制在图谱中记录 `source_conflict` 不确定性或冲突记录，不得静默择一。

---

## 2. 实体类型与实例边界

| 类型 | 含义 | 推荐 `scope` | 典型边界 |
|---|---|---|---|
| `Researcher` | 文中明确出现的研究者或作者 | `study_instance` 或 `concept` | 仅凭姓氏+首字母（如 `J. Zhang`）不自动合并；首篇作者元数据绝不套给次篇 |
| `Paper` | 当前论文或被明确讨论的被引论文 | `study_instance` | 当前论文与被引文献分开建点 |
| `Material` | 通用材料类别、化学体系或具体材料样品 | 类别用 `concept`；具体制备样品用 `study_instance` | 如 `NiFe-LDH` 通用类别 vs 论文 A 的 `NiFe-LDH-400°C` 样品 |
| `Method` | 实验、计算、表征或算法方法 | 通用方法用 `concept`；具体训练/配置实例用 `study_instance` | 通用方法（如 `DFT`）不等同于某篇论文具体参数配置的模型实例 |
| `Task` | 研究任务或目标 | `concept` | 如析氧反应（OER）、光谱分类等，必须有原文依据 |
| `Metric` | 评价或测量指标 | `concept` | 指标定义（如过电位 `η10`）与其具体数值结果分开 |
| `Result` | 数值结论、定性发现或关键性能结果 | `study_instance` | 保留来源、样本、条件、单位和精度，绝不跨篇求平均 |
| `Sample` | 具体样品、队列、批次或实验单元 | `study_instance` | 跨篇合并默认受保护 |
| `Dataset` | 具体数据集或特定划分/版本 | `study_instance` | 同名数据集需版本、规模或 accession 证据才可考虑合并 |
| `Condition` | 温度、压力、电解液、剂量、超参数等条件 | `study_instance` 或 `concept` | 不把不同论文条件拼成一次实验 |
| `Concept` | 文中真实出现且有科研价值的机制/概念 | `concept` | 不用于兜底无关短语 |
| `Other` | 任务明确需要但不属于以上类型的对象 | 视对象而定 | 在名称和 `definition_note` 中写明含义 |

`attributes` 采用来源隔离数组结构，每项包含 `name`、`value`、`unit`、`source_id`、`conditions` 和支持 `evidence`。未报告的属性绝不填 `0` 或空串，而是记录 `not_reported` 不确定性。

---

## 3. 有向关系谓词与条件约束

| 谓词 | 方向与使用边界 |
|---|---|
| `uses` | 研究/方法 → 实际使用的方法、材料、数据集；禁止由标题或同段共现推定 |
| `investigates` | 论文/研究 → 明确研究对象或科学任务 |
| `evaluates` | 方法/研究 → 被评价对象、任务或指标 |
| `measures` | 方法/实验 → 被测指标 |
| `reports` | 论文/研究 → 明确报告的结果 |
| `compares_with` | 对象 A → 直接比较对象 B；比较本身不蕴含优劣 |
| `outperforms` | 明确较优对象 → 明确较差对象；必须保留比较指标和条件，严禁反转 |
| `supports` | 证据/结果 → 被支持的结论 |
| `contradicts` | 结果/结论 → 直接矛盾的另一结果/结论；仅数值不同但条件不同不自动算矛盾 |
| `has_result` | 论文/方法/样品 → 来源专属结果节点 |
| `has_value` | 指标/结果 → 明确数值结果节点；保留单位与有效数字 |
| `has_condition` | 对象/方法/结果 → 明确实验条件 |
| `applied_to` | 方法 → 实际应用的材料、样品、数据集或任务 |
| `part_of` | 组成部分 → 整体，方向不可反转 |
| `authored_by` | 论文 → 经该论文自身元数据证实的作者 |
| `causes` | 原因 → 结果；仅在原文明示因果机制时使用 |
| `increases` / `decreases` | 作用因素 → 受影响指标；保留基线和条件 |
| `other` | 以上无法准确表达且任务必需的关系；必须提供 `predicate_label` |

`conditions` 为必填字段；若正文未说明实验条件，显式填写 `"所供正文未报告"`。跨篇平行边在合并时**永不自动折叠**，以保留各自实验条件、样品和来源。

---

## 4. 跨篇实体对齐、同名冲突与 N 篇增量更新

### 多信号候选生成与同名碰撞预警

`suggest_alignments.py` 结合 `extraction-hints.json` 提取以下保守候选信号（**绝不自动合并**）：
1. 规范标签匹配（大小写/NFKC/标点）；
2. 化学式、LaTeX 上下标与希腊字母归一（如 `CO_2` / `CO_{2}` / `CO₂` / `CO2`，`α-Al2O3` / `alpha-Al2O3`，`ResNet-50` / `ResNet50`）；
3. 保守单复数归一（`catalyst` / `catalysts`）；
4. 停用词感知首字母缩写与括号全称拆解（`Density Functional Theory (DFT)` ↔ `DFT`）；
5. 语料自动挖掘的缩略语全称表跨篇映射；
6. 研究者姓名与首字母匹配（仅首字母匹配时自动标 `homonym_risk=true`）；
7. 多词科学短语高词元 Jaccard 重合（≥ 0.67）；
8. **同名缩写碰撞预警**：当同一缩写在两篇论文中被展开为不同全称时（如 `SC` 分别为 `single crystal` 与 `spin coating`），自动标注 `corpus_homonym_collision_detected` 与 `homonym_risk=true`。

### 三类审读决策

- **`merged`**：两篇原文证实指向同一通用概念、类型一致、上下文相容且不混合研究实例或数值。保留既有节点 ID，合并双方别名、`surface_forms`、属性和证据。
- **`kept_distinct`**：类型不同、同名异义、仅首字母巧合、或不同论文中独立制备的样品/训练实例/数据集。若存在同名冲突，同步添加 `identity` 冲突记录。
- **`candidate_unresolved`**：可能同指但所供正文缺少定义、版本、组成或 accession 证据。自动生成 `unresolved_identity` 不确定性与 `unresolved` 变更日志，不强行合并也不伪装已证伪。

### N 篇增量更新不变式

第 2 篇、第 3 篇及后续论文逐篇调用 `merge_graphs.py` 合入主图谱时：
- 既有节点与边 ID **零重编号**（`primary_node_ids_renumbered = 0`、`primary_edge_ids_renumbered = 0`）；
- 所有新增、合并、保持不同、未决和冲突保留操作均追加至 `change_log` 与 `metadata.incremental_updates`；
- 合并后立即通过 `audit_graph.py` 扫描跨篇相反谓词、数值差异与条件差异。

---

## 5. 差异、冲突、未报告与异常处理

| 情形 | 记录方式 | 处理原则 |
|---|---|---|
| 来源条件差异 | 保留跨篇平行边 + 可选 `condition` 冲突 | 不合并、不平均、不自动判为矛盾 |
| 直接数值/定性冲突 | `conflicts` (`numeric`/`qualitative`, `both_retained`) | 保留双方来源、条件与逐字短引 |
| 实体同名冲突 | `alignments` (`kept_distinct`) + `conflicts` (`identity`) | 保持双节点并标明定义差异 |
| 段落文本序列化冲突 | `uncertainties` (`source_conflict`) | 保留双变体并说明采用依据 |
| 正文未报告字段 | `uncertainties` (`not_reported`) | 写明检索范围，不写成“研究未做”或常识填空 |
| 信息不足无法判断 | `uncertainties` (`unresolved_identity`/`unresolved_relation`) | 与“未报告”明确区分 |
| 材料缺失 / PDF 不可解析 | `uncertainties` (`missing_material`/`parse_failure`) + `status=partial` | 保留其余有效来源结果并写清人工接管点 |

---

## 6. 查询与确定性复核

- 所有查询必须由 `query_graph.py` 实际执行并绑定整份图谱的 `graph_sha256`。
- 每条查询结果同时输出：匹配项、去重 `subgraph`（节点/边 ID 集）、严格语句级 `evidence`（不把共享端点的无关来源混入关系证据）、`evidence_summary`（按 `direct`/`secondary`/`tentative` 统计）、`related_conflicts`、`related_uncertainties` 及确定性 `answer_summary`。
- `validate_graph.py` 通过重放全部查询计划逐字段比对输出，彻底杜绝手工编造或篡改查询结果；`validate_result.py` 进一步校验 `output_contract`、`validation.json` 指纹、嵌入式图谱/查询一致性与所有产物文件存在性。
