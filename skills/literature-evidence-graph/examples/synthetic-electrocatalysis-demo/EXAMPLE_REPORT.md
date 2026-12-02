> 注：以下报告由 `python3 -B examples/synthetic-electrocatalysis-demo/run_demo.py` 基于完全离线合成的 3 篇电催化示例如实运行生成，仅用于展示输出结构与质量标准，不冒充正式测试案例。

# Literature Evidence Knowledge Graph Report: Synthetic alkaline OER electrocatalysts (3-paper incremental demo)

- **Case ID**: `synthetic-demo-oer-3paper`
- **Graph SHA-256**: `23c108ecb472dff2e798cbd78c4ca76ac6a78a30616170bd00c5b10e79ec46ed`
- **Validation Status**: `valid=True` (`mode=complete`, errors=0, warnings=1)
- **Provenance Scorecard**: Grounding=95.7% | Attribution Purity=100.0% | Core Types=6/6 (100.0%) | Cross-Paper Aligned=4 | Conflict Capture=100.0%

## 1. Executive Scientific Answer

# 合成示例研究报告：碱性析氧反应（OER）三篇文献知识图谱构建

> **声明**：本报告基于人工构造的合成电催化材料（`10.0000/demo-oer-*`）生成，仅用于展示接口与输出标准。

## 1. 核心比较与量化结果（含归因与条件边界）
- **NiFe-LDH vs RuO2（作者实测 `author_result`）**：`demo-oer-1` 中单晶 NiFe-LDH 在 1 M KOH、25 °C、10 mA cm-2 下过电位为 **240 mV**、Tafel 斜率为 **38 mV dec-1**（`demo-oer-1/oer1-p2`, `demo-oer-1/oer1-t1`），优于 RuO2；`demo-oer-2` 中旋涂 NiFe LDH 薄膜在 **60 °C** 下达 **215 mV**（`demo-oer-2/oer2-p2`），亦优于 RuO2。
- **文献转述（`cited_report`）与作者推测（`author_hypothesis`）分离**：Gomez et al. 报道的 RuO2 290 mV 为背景引述（`demo-oer-1/oer1-p1`, `secondary`）；铁边缘位点提高 OER 转换频率为尚未验证假设（`demo-oer-1/oer1-p3`, `tentative`）。

## 2. 跨篇对齐、同名冲突与未报告边界
- **概念合并**：`NiFe-LDH`/`NiFe LDH`、`Oxygen Evolution Reaction`/`OER`、`RuO2`、`overpotential` 完成跨篇对齐并保留各自 `Result`/`Condition` 实例节点。
- **同名缩写碰撞（`kept_distinct` + `identity` 冲突）**：缩写 `SC` 在 `demo-oer-1` 指样品形态 `single crystal`（`oer1-p2`），在 `demo-oer-2` 指制备方法 `spin coating`（`oer2-p1`），严格保持独立。
- **数值差异与冲突保留**：`demo-oer-3` 报道商业 NiFe-LDH 在 25 °C 下因碳酸盐毒化升至 **285 mV**（`demo-oer-3/oer3-p1`），与 `demo-oer-1` 同温结果（240 mV）共同保留于 `x-nife-overpotential`。
- **未决身份与未报告项**：`Catalyst-X` 缺少金属比例与批号信息（`demo-oer-2/oer2-p3`, `demo-oer-3/oer3-p2`），记为 `candidate_unresolved` 与 `not_reported`。

## 2. Source Registry & Graph Inventory

| source_id | DOI | Title | Paragraphs |
|---|---|---|---:|
| `demo-oer-1` | 10.0000/demo-oer-1 | Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction | 5 |
| `demo-oer-2` | 10.0000/demo-oer-2 | Synthetic Study 2: Spin-Coated NiFe LDH Thin Films for Alkaline OER | 3 |
| `demo-oer-3` | 10.0000/demo-oer-3 | Synthetic Study 3: Re-evaluation of NiFe-LDH Durability in 1 M KOH | 2 |

## 3. Cross-Paper Comparison Matrix

| Node | Type | Scope | Sources | Per-Source Findings (Attributes & Relations) | Conflicts |
|---|---|---|---|---|---|
| `p1-eta` **overpotential** | Metric | concept | demo-oer-1, demo-oer-2, demo-oer-3 | **demo-oer-1**: --has_value--> 240 mV overpotential (NiFe-LDH SC, 25 °C) [demo-oer-1/oer1-p2]<br>**demo-oer-2**: --has_value--> 215 mV overpotential (spin-coated NiFe LDH, 60 °C) [demo-oer-2/oer2-p2]<br>**demo-oer-3**: --has_value--> 285 mV overpotential (commercial NiFe-LDH, 25 °C) [demo-oer-3/oer3-p1] | — |
| `p1-nife` **NiFe-LDH** | Material | concept | demo-oer-1, demo-oer-2, demo-oer-3 | **demo-oer-1**: overpotential_10mA=240 mV (1 M KOH, 25 °C, 10 mA cm-2; [demo-oer-1/oer1-p2]); --outperforms--> RuO2 [demo-oer-1/oer1-p2]; --applied_to--> Oxygen Evolution Reaction [demo-oer-1/oer1-p2]<br>**demo-oer-2**: overpotential_10mA=215 mV (1 M KOH, 60 °C, 10 mA cm-2; [demo-oer-2/oer2-p2]); --outperforms--> RuO2 [demo-oer-2/oer2-p2]; --applied_to--> Oxygen Evolution Reaction [demo-oer-2/oer2-p1]; <--applied_to-- spin coating [demo-oer-2/oer2-p1]<br>**demo-oer-3**: overpotential_10mA=285 mV (1 M KOH, 25 °C, 10 mA cm-2 (commercial, carbonate poisoning); [demo-oer-3/oer3-p1]); --has_result--> 285 mV overpotential (commercial NiFe-LDH, 25 °C) [demo-oer-3/oer3-p1] | x-nife-overpotential (numeric) |
| `p1-oer` **Oxygen Evolution Reaction** | Task | concept | demo-oer-1, demo-oer-2, demo-oer-3 | **demo-oer-1**: <--investigates-- Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction [demo-oer-1/abstract]; <--applied_to-- NiFe-LDH [demo-oer-1/oer1-p2]; <--applied_to-- RuO2 [demo-oer-1/oer1-p1]; <--increases-- iron edge sites [demo-oer-1/oer1-p3]<br>**demo-oer-2**: <--applied_to-- NiFe-LDH [demo-oer-2/oer2-p1]<br>**demo-oer-3**: <--applied_to-- Catalyst-X [demo-oer-3/oer3-p2] | — |
| `p1-ruo2` **RuO2** | Material | concept | demo-oer-1, demo-oer-2 | **demo-oer-1**: <--outperforms-- NiFe-LDH [demo-oer-1/oer1-p2]; --applied_to--> Oxygen Evolution Reaction [demo-oer-1/oer1-p1]<br>**demo-oer-2**: <--outperforms-- NiFe-LDH [demo-oer-2/oer2-p2] | — |
| `p1-sc` **single crystal** | Sample | study_instance | demo-oer-1 | **demo-oer-1**: --has_result--> 240 mV overpotential (NiFe-LDH SC, 25 °C) [demo-oer-1/oer1-p2] | x-homonym-sc (identity) |
| `p2-catx` **Catalyst-X** | Sample | study_instance | demo-oer-2 | **demo-oer-2**: referenced | — |
| `p2-sc` **spin coating** | Method | concept | demo-oer-2 | **demo-oer-2**: --applied_to--> NiFe-LDH [demo-oer-2/oer2-p1] | x-homonym-sc (identity) |
| `p3-catx` **Catalyst-X** | Sample | study_instance | demo-oer-3 | **demo-oer-3**: --applied_to--> Oxygen Evolution Reaction [demo-oer-3/oer3-p2] | — |

## 4. Entity Alignments & Homonym Boundaries

| Alignment ID | Decision | Members | Rationale | Evidence |
|---|---|---|---|---|
| `a001` | `merged` | p1-nife, p2-nife | Same NiFe layered double hydroxide material class (hyphenation variant). | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)”<br>`demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.” |
| `a002` | `merged` | p1-oer, p2-oer | Paper 1 defines Oxygen Evolution Reaction (OER), matching Paper 2 OER. | `demo-oer-1/oer1-p2` (direct): “oxygen evolution reaction (OER)”<br>`demo-oer-2/oer2-p1` (direct): “for OER benchmarking.” |
| `a003` | `merged` | p1-ruo2, p2-ruo2 | Same RuO2 reference benchmark oxide. | `demo-oer-1/oer1-p1` (secondary): “Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.”<br>`demo-oer-2/oer2-p2` (direct): “and outperforms RuO2.” |
| `a004` | `merged` | p1-eta, p2-eta | Same overpotential evaluation metric concept. | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV”<br>`demo-oer-2/oer2-p2` (direct): “reaches an overpotential of 215 mV” |
| `a005` | `kept_distinct` | p1-sc, p2-sc | Homonym acronym collision: SC = single crystal (Sample) in Paper 1 vs spin coating (Method) in Paper 2. | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC)”<br>`demo-oer-2/oer2-p1` (direct): “via spin coating (SC)” |
| `a006` | `merged` | p1-nife, p3-nife | Same NiFe-LDH material concept; overpotential values kept source- and condition-scoped. | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)”<br>`demo-oer-3/oer3-p1` (direct): “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C” |
| `a007` | `merged` | p1-oer, p3-oer | Same OER task concept. | `demo-oer-1/oer1-p2` (direct): “oxygen evolution reaction (OER)”<br>`demo-oer-3/oer3-p2` (direct): “tested for OER” |
| `a008` | `merged` | p1-eta, p3-eta | Same overpotential evaluation metric concept. | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV”<br>`demo-oer-3/oer3-p1` (direct): “overpotential of 285 mV” |
| `a009` | `candidate_unresolved` | p2-catx, p3-catx | Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession. | `demo-oer-2/oer2-p3` (direct): “Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.”<br>`demo-oer-3/oer3-p2` (direct): “An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.” |

## 5. Conflicts & Unreported Boundaries

- **Conflict `x-homonym-sc`** (identity; `kept_distinct`): Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2.
- **Conflict `x-nife-overpotential`** (numeric; `both_retained`): At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning).
- **Uncertainty `u001`** (`unresolved_identity`): Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession.
- **Uncertainty `u-catx-comp`** (`not_reported`): Metal ratio and compositional formula for Catalyst-X are not reported in demo-oer-2 (oer2-p3) or demo-oer-3 (oer3-p2).

## 6. Executed Queries & Evidence Proof Trace

### `q1` (relation — **answered**)
- **Question**: Which electrocatalysts outperform RuO2 as author-reported experimental results (excluding cited literature)?
- **Answer Summary**: Found 2 grounded match(es) supported by 2 quote(s) from [demo-oer-1, demo-oer-2]. Highlights: NiFe-LDH --outperforms--> RuO2 (cond: OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV); author_result; [demo-oer-1/oer1-p2]); NiFe-LDH --outperforms--> RuO2 (cond: 1 M KOH, 60 °C, 10 mA cm-2 (215 mV); author_result; [demo-oer-2/oer2-p2]). Related flags: 1 conflict(s), 0 uncertainty record(s).
- **Evidence**: `demo-oer-1/oer1-p2` “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” ; `demo-oer-2/oer2-p2` “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2.”

### `q2` (compare — **answered**)
- **Question**: Compare all three papers' experimental statements, metrics, and conditions on NiFe-LDH without averaging values.
- **Answer Summary**: Comparison status 'cross_source' across 3 source(s) [demo-oer-1, demo-oer-2, demo-oer-3] with 9 statement match(es); statements remain source-scoped. Highlights: NiFe-LDH --outperforms--> RuO2 (cond: OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV); author_result; [demo-oer-1/oer1-p2]); NiFe-LDH --applied_to--> Oxygen Evolution Reaction (cond: 1 M KOH, 25 °C; author_result; [demo-oer-1/oer1-p2]); NiFe-LDH --outperforms--> RuO2 (cond: 1 M KOH, 60 °C, 10 mA cm-2 (215 mV); author_result; [demo-oer-2/oer2-p2]); NiFe-LDH --applied_to--> Oxygen Evolution Reaction (cond: 1 M KOH, 60 °C; author_result; [demo-oer-2/oer2-p1]). Related flags: 2 conflict(s), 0 uncertainty record(s).
- **Evidence**: `demo-oer-1/oer1-p2` “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” ; `demo-oer-1/oer1-p2` “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)” ; `demo-oer-2/oer2-p2` “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2.” ; `demo-oer-2/oer2-p1` “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.” ; `demo-oer-2/oer2-p1` “We fabricated NiFe LDH films via spin coating (SC)”

### `q3` (path — **answered**)
- **Question**: Is there a directed 'increases' path from iron edge sites to OER, and what is its evidence strength?
- **Answer Summary**: Found 1 shortest path(s) (hop count: 1) across source(s) [demo-oer-1]. Highlights: iron edge sites --increases--> Oxygen Evolution Reaction (cond: alkaline operation (unverified hypothesis); author_hypothesis; [demo-oer-1/oer1-p3]).
- **Evidence**: `demo-oer-1/oer1-p3` “We hypothesize that iron edge sites may increase OER turnover frequency under alkaline operation.”

### `q4` (conflicts_and_uncertainties — **answered**)
- **Question**: Which homonym collisions, numeric discrepancies, and unresolved specimen identities exist across the 3 papers?
- **Answer Summary**: Returned 6 conflict/uncertainty/unresolved-alignment record(s) across source(s) [demo-oer-1, demo-oer-2, demo-oer-3]. Highlights: [conflict:x-homonym-sc] Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2.; [conflict:x-nife-overpotential] At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (comm; [uncertainty:u001] Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession.; [uncertainty:u-catx-comp] Metal ratio and compositional formula for Catalyst-X are not reported in demo-oer-2 (oer2-.
- **Evidence**: `demo-oer-1/oer1-p2` “NiFe-LDH single crystal (SC)” ; `demo-oer-2/oer2-p1` “via spin coating (SC)” ; `demo-oer-1/oer1-p2` “lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” ; `demo-oer-3/oer3-p1` “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.” ; `demo-oer-2/oer2-p3` “Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.”

### `q5` (relation — **not_reported_in_supplied_corpus**)
- **Question**: Is a direct 'contradicts' relation reported between NiFe-LDH and RuO2?
- **Answer Summary**: Not reported in the supplied corpus (searched sources: demo-oer-1, demo-oer-2, demo-oer-3).
