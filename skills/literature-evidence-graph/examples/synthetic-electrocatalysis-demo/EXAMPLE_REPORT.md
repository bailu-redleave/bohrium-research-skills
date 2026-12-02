> **示意输出声明（SYNTHETIC EXAMPLE OUTPUT）**：本报告由 `run_demo.py` 基于人工构造的 3 篇虚拟电催化材料（DOI `10.0000/demo-oer-*`）实时生成，仅用于展示 v4.0 技能的全 6 类科研实体（含 `Paper`/`Researcher`/`Material`/`Method`/`Task`/`Metric`/`Result`/`Sample`/`Condition`）可读图谱输出与查询证据格式，**不是官方正式案例或预制答案**。

# Literature Evidence Graph: synthetic-demo-oer-3paper

**Topic**: Synthetic alkaline OER electrocatalysts (3-paper incremental demo)

## Overview

- **Sources**: 3 | **Nodes**: 23 (4 cross-paper aligned) | **Edges**: 21
- **Alignments**: 9 | **Conflicts**: 2 | **Uncertainties**: 2 | **Change Records**: 31
- **Entity Types**: Concept: 1, Condition: 2, Material: 2, Method: 1, Metric: 2, Paper: 3, Researcher: 4, Result: 4, Sample: 3, Task: 1
- **Claim Types**: author_hypothesis: 1, author_result: 19, cited_report: 1

## Sources

| source_id | DOI | Title | Authors | Format | Material | Paragraphs |
|---|---|---|---|---|---|---:|
| `demo-oer-1` | 10.0000/demo-oer-1 | Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction | Lin Wei; Alex Chen | json | examples/synthetic-electrocatalysis-demo/paper1.json | 5 |
| `demo-oer-2` | 10.0000/demo-oer-2 | Synthetic Study 2: Spin-Coated NiFe LDH Thin Films for Alkaline OER | Maria Novak | json | examples/synthetic-electrocatalysis-demo/paper2.json | 3 |
| `demo-oer-3` | 10.0000/demo-oer-3 | Synthetic Study 3: Re-evaluation of NiFe-LDH Durability in 1 M KOH | Kenji Sato | json | examples/synthetic-electrocatalysis-demo/paper3.json | 2 |

## Graph Diagram

```mermaid
flowchart LR
  p1_paper["Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction (Paper)"]
  p1_auth1["Lin Wei (Researcher)"]
  p1_auth2["Alex Chen (Researcher)"]
  p1_nife["NiFe-LDH (Material) [3 src]"]
  p1_oer["Oxygen Evolution Reaction (Task) [3 src]"]
  p1_ruo2["RuO2 (Material) [2 src]"]
  p1_sc["single crystal (Sample)"]
  p1_eta["overpotential (Metric) [3 src]"]
  p1_tafel["Tafel slope (Metric)"]
  p1_res_240["240 mV overpotential (NiFe-LDH SC, 25 °C) (Result)"]
  p1_res_tafel["38 mV dec-1 Tafel slope (NiFe-LDH SC) (Result)"]
  p1_cond_25c["1 M KOH at 25 °C (10 mA cm-2) (Condition)"]
  p1_iron_sites["iron edge sites (Concept)"]
  p2_paper["Synthetic Study 2: Spin-Coated NiFe LDH Thin Films for Alkaline OER (Paper)"]
  p2_auth1["Maria Novak (Researcher)"]
  p2_sc["spin coating (Method)"]
  p2_res_215["215 mV overpotential (spin-coated NiFe LDH, 60 °C) (Result)"]
  p2_cond_60c["1 M KOH at 60 °C (10 mA cm-2) (Condition)"]
  p2_catx["Catalyst-X (Sample)"]
  p3_paper["Synthetic Study 3: Re-evaluation of NiFe-LDH Durability in 1 M KOH (Paper)"]
  p3_auth1["Kenji Sato (Researcher)"]
  p3_res_285["285 mV overpotential (commercial NiFe-LDH, 25 °C) (Result)"]
  p3_catx["Catalyst-X (Sample)"]
  p1_paper -->|"authored_by [demo-oer-1]"| p1_auth1
  p1_paper -->|"authored_by [demo-oer-1]"| p1_auth2
  p1_paper -->|"investigates [demo-oer-1]"| p1_oer
  p1_nife -->|"outperforms [demo-oer-1]"| p1_ruo2
  p1_nife -->|"applied_to [demo-oer-1]"| p1_oer
  p1_ruo2 -.->|"applied_to [demo-oer-1]"| p1_oer
  p1_iron_sites -.->|"increases [demo-oer-1]"| p1_oer
  p1_sc -->|"has_result [demo-oer-1]"| p1_res_240
  p1_eta -->|"has_value [demo-oer-1]"| p1_res_240
  p1_tafel -->|"has_value [demo-oer-1]"| p1_res_tafel
  p1_res_240 -->|"has_condition [demo-oer-1]"| p1_cond_25c
  p2_paper -->|"authored_by [demo-oer-2]"| p2_auth1
  p1_nife -->|"outperforms [demo-oer-2]"| p1_ruo2
  p1_nife -->|"applied_to [demo-oer-2]"| p1_oer
  p2_sc -->|"applied_to [demo-oer-2]"| p1_nife
  p1_eta -->|"has_value [demo-oer-2]"| p2_res_215
  p2_res_215 -->|"has_condition [demo-oer-2]"| p2_cond_60c
  p3_paper -->|"authored_by [demo-oer-3]"| p3_auth1
  p3_catx -->|"applied_to [demo-oer-3]"| p1_oer
  p1_nife -->|"has_result [demo-oer-3]"| p3_res_285
  p1_eta -->|"has_value [demo-oer-3]"| p3_res_285
```

## Nodes

| ID | Type | Scope | Canonical Name | Aliases | Attributes | Sources | Evidence |
|---|---|---|---|---|---|---|---|
| `p1-paper` | Paper | study_instance | **Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction** | — | — | demo-oer-1 | `demo-oer-1/abstract` (direct): “We synthesize NiFe-LDH single crystal (SC) electrocatalysts for the oxygen evolution reaction (OER) and achieve an overpotential of 240 mV a” |
| `p1-auth1` | Researcher | study_instance | **Lin Wei** | — | — | demo-oer-1 | `demo-oer-1/abstract` (direct): “We synthesize NiFe-LDH single crystal (SC) electrocatalysts for the oxygen evolution reaction (OER) and achieve an overpotential of 240 mV a” |
| `p1-auth2` | Researcher | study_instance | **Alex Chen** | — | — | demo-oer-1 | `demo-oer-1/abstract` (direct): “We synthesize NiFe-LDH single crystal (SC) electrocatalysts for the oxygen evolution reaction (OER) and achieve an overpotential of 240 mV a” |
| `p1-nife` | Material | concept | **NiFe-LDH** | NiFe-LDH single crystal; NiFe LDH | overpotential_10mA=240 mV [demo-oer-1; 1 M KOH, 25 °C, 10 mA cm-2]<br>overpotential_10mA=215 mV [demo-oer-2; 1 M KOH, 60 °C, 10 mA cm-2]<br>overpotential_10mA=285 mV [demo-oer-3; 1 M KOH, 25 °C, 10 mA cm-2 (commercial, carbonate poisoning)] | demo-oer-1, demo-oer-2, demo-oer-3 | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)”<br>`demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.”<br>`demo-oer-3/oer3-p1` (direct): “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C” |
| `p1-oer` | Task | concept | **Oxygen Evolution Reaction** | OER | — | demo-oer-1, demo-oer-2, demo-oer-3 | `demo-oer-1/oer1-p2` (direct): “oxygen evolution reaction (OER)”<br>`demo-oer-2/oer2-p1` (direct): “for OER benchmarking.”<br>`demo-oer-3/oer3-p2` (direct): “tested for OER” |
| `p1-ruo2` | Material | concept | **RuO2** | — | — | demo-oer-1, demo-oer-2 | `demo-oer-1/oer1-p1` (secondary): “Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.”<br>`demo-oer-2/oer2-p2` (direct): “and outperforms RuO2.” |
| `p1-sc` | Sample | study_instance | **single crystal** | SC | — | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC)” |
| `p1-eta` | Metric | concept | **overpotential** | — | — | demo-oer-1, demo-oer-2, demo-oer-3 | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV”<br>`demo-oer-2/oer2-p2` (direct): “reaches an overpotential of 215 mV”<br>`demo-oer-3/oer3-p1` (direct): “overpotential of 285 mV” |
| `p1-tafel` | Metric | concept | **Tafel slope** | — | — | demo-oer-1 | `demo-oer-1/oer1-t1` (direct): “Tafel slope (mV dec-1)” |
| `p1-res-240` | Result | study_instance | **240 mV overpotential (NiFe-LDH SC, 25 °C)** | — | — | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” |
| `p1-res-tafel` | Result | study_instance | **38 mV dec-1 Tafel slope (NiFe-LDH SC)** | — | — | demo-oer-1 | `demo-oer-1/oer1-t1` (direct): “NiFe-LDH SC /| 240 /| 38” |
| `p1-cond-25c` | Condition | study_instance | **1 M KOH at 25 °C (10 mA cm-2)** | — | — | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “at 10 mA cm-2 in 1 M KOH at 25 °C.” |
| `p1-iron-sites` | Concept | concept | **iron edge sites** | — | — | demo-oer-1 | `demo-oer-1/oer1-p3` (tentative): “We hypothesize that iron edge sites may increase OER turnover frequency” |
| `p2-paper` | Paper | study_instance | **Synthetic Study 2: Spin-Coated NiFe LDH Thin Films for Alkaline OER** | — | — | demo-oer-2 | `demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.” |
| `p2-auth1` | Researcher | study_instance | **Maria Novak** | — | — | demo-oer-2 | `demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.” |
| `p2-sc` | Method | concept | **spin coating** | SC | — | demo-oer-2 | `demo-oer-2/oer2-p1` (direct): “via spin coating (SC)” |
| `p2-res-215` | Result | study_instance | **215 mV overpotential (spin-coated NiFe LDH, 60 °C)** | — | — | demo-oer-2 | `demo-oer-2/oer2-p2` (direct): “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2” |
| `p2-cond-60c` | Condition | study_instance | **1 M KOH at 60 °C (10 mA cm-2)** | — | — | demo-oer-2 | `demo-oer-2/oer2-p2` (direct): “At 60 °C in 1 M KOH” |
| `p2-catx` | Sample | study_instance | **Catalyst-X** | — | — | demo-oer-2 | `demo-oer-2/oer2-p3` (direct): “Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.” |
| `p3-paper` | Paper | study_instance | **Synthetic Study 3: Re-evaluation of NiFe-LDH Durability in 1 M KOH** | — | — | demo-oer-3 | `demo-oer-3/oer3-p1` (direct): “In contrast to earlier reports, commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonat” |
| `p3-auth1` | Researcher | study_instance | **Kenji Sato** | — | — | demo-oer-3 | `demo-oer-3/oer3-p1` (direct): “In contrast to earlier reports, commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonat” |
| `p3-res-285` | Result | study_instance | **285 mV overpotential (commercial NiFe-LDH, 25 °C)** | — | — | demo-oer-3 | `demo-oer-3/oer3-p1` (direct): “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.” |
| `p3-catx` | Sample | study_instance | **Catalyst-X** | — | — | demo-oer-3 | `demo-oer-3/oer3-p2` (direct): “An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.” |

## Relations

| ID | Subject | Predicate | Object | Conditions | Claim / Strength | Sources | Evidence |
|---|---|---|---|---|---|---|---|
| `p1-e-auth1` | Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction | `authored_by` | Lin Wei | Document author metadata | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/abstract` (direct): “We synthesize NiFe-LDH single crystal (SC) electrocatalysts for the oxygen evolution reaction (OER) and achieve an overpotential of 240 mV a” |
| `p1-e-auth2` | Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction | `authored_by` | Alex Chen | Document author metadata | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/abstract` (direct): “We synthesize NiFe-LDH single crystal (SC) electrocatalysts for the oxygen evolution reaction (OER) and achieve an overpotential of 240 mV a” |
| `p1-e0` | Synthetic Study 1: NiFe-LDH Single Crystals for Oxygen Evolution Reaction | `investigates` | Oxygen Evolution Reaction | 1 M KOH, 25 °C | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/abstract` (direct): “We synthesize NiFe-LDH single crystal (SC) electrocatalysts for the oxygen evolution reaction (OER)” |
| `p1-e1` | NiFe-LDH | `outperforms` | RuO2 | OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV) | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” |
| `p1-e2` | NiFe-LDH | `applied_to` | Oxygen Evolution Reaction | 1 M KOH, 25 °C | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)” |
| `p1-e3` | RuO2 | `applied_to` | Oxygen Evolution Reaction | 1 M KOH (cited report, 290 mV) | `cited_report` / `secondary` | demo-oer-1 | `demo-oer-1/oer1-p1` (secondary): “Previous work by Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.” |
| `p1-e4` | iron edge sites | `increases` | Oxygen Evolution Reaction | alkaline operation (unverified hypothesis) | `author_hypothesis` / `tentative` | demo-oer-1 | `demo-oer-1/oer1-p3` (tentative): “We hypothesize that iron edge sites may increase OER turnover frequency under alkaline operation.” |
| `p1-e5` | single crystal | `has_result` | 240 mV overpotential (NiFe-LDH SC, 25 °C) | 1 M KOH, 25 °C, 10 mA cm-2 | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” |
| `p1-e6` | overpotential | `has_value` | 240 mV overpotential (NiFe-LDH SC, 25 °C) | 1 M KOH, 25 °C, 10 mA cm-2 | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” |
| `p1-e7` | Tafel slope | `has_value` | 38 mV dec-1 Tafel slope (NiFe-LDH SC) | 1 M KOH, 25 °C | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/oer1-t1` (direct): “Tafel slope (mV dec-1) ; NiFe-LDH SC /| 240 /| 38” |
| `p1-e8` | 240 mV overpotential (NiFe-LDH SC, 25 °C) | `has_condition` | 1 M KOH at 25 °C (10 mA cm-2) | 1 M KOH, 25 °C, 10 mA cm-2 | `author_result` / `direct` | demo-oer-1 | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.” |
| `p2-e-auth1` | Synthetic Study 2: Spin-Coated NiFe LDH Thin Films for Alkaline OER | `authored_by` | Maria Novak | Document author metadata | `author_result` / `direct` | demo-oer-2 | `demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.” |
| `p2-e1` | NiFe-LDH | `outperforms` | RuO2 | 1 M KOH, 60 °C, 10 mA cm-2 (215 mV) | `author_result` / `direct` | demo-oer-2 | `demo-oer-2/oer2-p2` (direct): “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2.” |
| `p2-e2` | NiFe-LDH | `applied_to` | Oxygen Evolution Reaction | 1 M KOH, 60 °C | `author_result` / `direct` | demo-oer-2 | `demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.” |
| `p2-e3` | spin coating | `applied_to` | NiFe-LDH | film fabrication | `author_result` / `direct` | demo-oer-2 | `demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC)” |
| `p2-e4` | overpotential | `has_value` | 215 mV overpotential (spin-coated NiFe LDH, 60 °C) | 1 M KOH, 60 °C, 10 mA cm-2 | `author_result` / `direct` | demo-oer-2 | `demo-oer-2/oer2-p2` (direct): “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2” |
| `p2-e5` | 215 mV overpotential (spin-coated NiFe LDH, 60 °C) | `has_condition` | 1 M KOH at 60 °C (10 mA cm-2) | 1 M KOH, 60 °C | `author_result` / `direct` | demo-oer-2 | `demo-oer-2/oer2-p2` (direct): “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV” |
| `p3-e-auth1` | Synthetic Study 3: Re-evaluation of NiFe-LDH Durability in 1 M KOH | `authored_by` | Kenji Sato | Document author metadata | `author_result` / `direct` | demo-oer-3 | `demo-oer-3/oer3-p1` (direct): “In contrast to earlier reports, commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonat” |
| `p3-e1` | Catalyst-X | `applied_to` | Oxygen Evolution Reaction | 所供正文未报告 | `author_result` / `direct` | demo-oer-3 | `demo-oer-3/oer3-p2` (direct): “An auxiliary specimen named Catalyst-X was tested for OER” |
| `p3-e2` | NiFe-LDH | `has_result` | 285 mV overpotential (commercial NiFe-LDH, 25 °C) | 1 M KOH, 25 °C, commercial sample with carbonate poisoning | `author_result` / `direct` | demo-oer-3 | `demo-oer-3/oer3-p1` (direct): “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.” |
| `p3-e3` | overpotential | `has_value` | 285 mV overpotential (commercial NiFe-LDH, 25 °C) | 1 M KOH, 25 °C | `author_result` / `direct` | demo-oer-3 | `demo-oer-3/oer3-p1` (direct): “overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C” |

## Alignment Decisions

| alignment_id | decision | member_node_ids | rationale | evidence |
|---|---|---|---|---|
| a001 | merged | p1-nife, p2-nife | Same NiFe layered double hydroxide material class (hyphenation variant). | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)”<br>`demo-oer-2/oer2-p1` (direct): “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.” |
| a002 | merged | p1-oer, p2-oer | Paper 1 defines Oxygen Evolution Reaction (OER), matching Paper 2 OER. | `demo-oer-1/oer1-p2` (direct): “oxygen evolution reaction (OER)”<br>`demo-oer-2/oer2-p1` (direct): “for OER benchmarking.” |
| a003 | merged | p1-ruo2, p2-ruo2 | Same RuO2 reference benchmark oxide. | `demo-oer-1/oer1-p1` (secondary): “Gomez et al. [5] reported that RuO2 exhibits an overpotential of 290 mV for OER in 1 M KOH.”<br>`demo-oer-2/oer2-p2` (direct): “and outperforms RuO2.” |
| a004 | merged | p1-eta, p2-eta | Same overpotential evaluation metric concept. | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV”<br>`demo-oer-2/oer2-p2` (direct): “reaches an overpotential of 215 mV” |
| a005 | kept_distinct | p1-sc, p2-sc | Homonym acronym collision: SC = single crystal (Sample) in Paper 1 vs spin coating (Method) in Paper 2. | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC)”<br>`demo-oer-2/oer2-p1` (direct): “via spin coating (SC)” |
| a006 | merged | p1-nife, p3-nife | Same NiFe-LDH material concept; overpotential values kept source- and condition-scoped. | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)”<br>`demo-oer-3/oer3-p1` (direct): “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C” |
| a007 | merged | p1-oer, p3-oer | Same OER task concept. | `demo-oer-1/oer1-p2` (direct): “oxygen evolution reaction (OER)”<br>`demo-oer-3/oer3-p2` (direct): “tested for OER” |
| a008 | merged | p1-eta, p3-eta | Same overpotential evaluation metric concept. | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV”<br>`demo-oer-3/oer3-p1` (direct): “overpotential of 285 mV” |
| a009 | candidate_unresolved | p2-catx, p3-catx | Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession. | `demo-oer-2/oer2-p3` (direct): “Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.”<br>`demo-oer-3/oer3-p2` (direct): “An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.” |

## Conflicts

| conflict_id | kind | description | resolution | evidence |
|---|---|---|---|---|
| x-homonym-sc | identity | Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2. | kept_distinct | `demo-oer-1/oer1-p2` (direct): “NiFe-LDH single crystal (SC)”<br>`demo-oer-2/oer2-p1` (direct): “via spin coating (SC)” |
| x-nife-overpotential | numeric | At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning). | both_retained | `demo-oer-1/oer1-p2` (direct): “lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.”<br>`demo-oer-3/oer3-p1` (direct): “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.” |

## Uncertainties

| uncertainty_id | kind | description | provenance | evidence |
|---|---|---|---|---|
| u001 | unresolved_identity | Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession. | sources=demo-oer-2, demo-oer-3; paragraphs=oer2-p3, oer3-p2 | `demo-oer-2/oer2-p3` (direct): “Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.”<br>`demo-oer-3/oer3-p2` (direct): “An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.” |
| u-catx-comp | not_reported | Metal ratio and compositional formula for Catalyst-X are not reported in demo-oer-2 (oer2-p3) or demo-oer-3 (oer3-p2). | sources=demo-oer-2, demo-oer-3; paragraphs= | No paragraph evidence; see description |

## Incremental Change Log

| change_id | operation | target_ids | details |
|---|---|---|---|
| c001 | merged | p1-nife, p2-nife | Same NiFe layered double hydroxide material class (hyphenation variant). |
| c002 | merged | p1-oer, p2-oer | Paper 1 defines Oxygen Evolution Reaction (OER), matching Paper 2 OER. |
| c003 | merged | p1-ruo2, p2-ruo2 | Same RuO2 reference benchmark oxide. |
| c004 | merged | p1-eta, p2-eta | Same overpotential evaluation metric concept. |
| c005 | added | p2-paper | Added from the incoming paper without identity merging |
| c006 | added | p2-auth1 | Added from the incoming paper without identity merging |
| c007 | added | p2-sc | Added from the incoming paper without identity merging |
| c008 | added | p2-res-215 | Added from the incoming paper without identity merging |
| c009 | added | p2-cond-60c | Added from the incoming paper without identity merging |
| c010 | added | p2-catx | Added from the incoming paper without identity merging |
| c011 | kept_distinct | p1-sc, p2-sc | kept_distinct: Homonym acronym collision: SC = single crystal (Sample) in Paper 1 vs spin coating (Method) in Paper 2. |
| c012 | added | p2-e-auth1 | Added incoming-paper relation without cross-paper edge collapsing |
| c013 | added | p2-e1 | Added incoming-paper relation without cross-paper edge collapsing |
| c014 | added | p2-e2 | Added incoming-paper relation without cross-paper edge collapsing |
| c015 | added | p2-e3 | Added incoming-paper relation without cross-paper edge collapsing |
| c016 | added | p2-e4 | Added incoming-paper relation without cross-paper edge collapsing |
| c017 | added | p2-e5 | Added incoming-paper relation without cross-paper edge collapsing |
| c018 | merged | p1-nife, p3-nife | Same NiFe-LDH material concept; overpotential values kept source- and condition-scoped. |
| c019 | merged | p1-oer, p3-oer | Same OER task concept. |
| c020 | merged | p1-eta, p3-eta | Same overpotential evaluation metric concept. |
| c021 | added | p3-paper | Added from the incoming paper without identity merging |
| c022 | added | p3-auth1 | Added from the incoming paper without identity merging |
| c023 | added | p3-res-285 | Added from the incoming paper without identity merging |
| c024 | added | p3-catx | Added from the incoming paper without identity merging |
| c025 | unresolved | p2-catx, p3-catx | candidate_unresolved: Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession. |
| c026 | added | p3-e-auth1 | Added incoming-paper relation without cross-paper edge collapsing |
| c027 | added | p3-e1 | Added incoming-paper relation without cross-paper edge collapsing |
| c028 | added | p3-e2 | Added incoming-paper relation without cross-paper edge collapsing |
| c029 | added | p3-e3 | Added incoming-paper relation without cross-paper edge collapsing |
| c-conf-030 | conflict_retained | p1-sc, p2-sc | Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2. |
| c-conf-031 | conflict_retained | p1-nife | At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning). |

---

# Query Evidence Report

Graph SHA-256: `64a2040572d7ab4ee582d61916a1a6ef7e0367f145df956ad54a384e6fb62036`

## q1: Which electrocatalysts outperform RuO2 as author-reported experimental results (excluding cited literature)?

- **Type**: `relation`
- **Status**: **answered**
- **Summary**: Found 2 grounded match(es) supported by 2 quote(s) from [demo-oer-1, demo-oer-2]. Highlights: NiFe-LDH --outperforms--> RuO2 (cond: OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV); author_result; [demo-oer-1/oer1-p2]); NiFe-LDH --outperforms--> RuO2 (cond: 1 M KOH, 60 °C, 10 mA cm-2 (215 mV); author_result; [demo-oer-2/oer2-p2]). Related flags: 1 conflict(s), 0 uncertainty record(s).
- **Parameters**: `{"claim_type": "author_result", "object": "p1-ruo2", "predicate": "outperforms"}`
- **Supporting Sources**: demo-oer-1, demo-oer-2
- **Evidence Strength Breakdown**: `{"direct": 2}`

```mermaid
flowchart LR
  p1_nife["NiFe-LDH (p1-nife)"]
  p1_ruo2["RuO2 (p1-ruo2)"]
  p1_nife -->|"outperforms [demo-oer-1]"| p1_ruo2
  p1_nife -->|"outperforms [demo-oer-2]"| p1_ruo2
```

### Match 1

- `p1-e1` **NiFe-LDH** — `outperforms` → **RuO2**; conditions: OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV); claim: `author_result`; evidence: `direct`.

### Match 2

- `p2-e1` **NiFe-LDH** — `outperforms` → **RuO2**; conditions: 1 M KOH, 60 °C, 10 mA cm-2 (215 mV); claim: `author_result`; evidence: `direct`.

**Related Conflicts**:
- `x-nife-overpotential` (numeric; both_retained): At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning).

**Supporting Quotations**:

- `demo-oer-1` / `oer1-p2`; Results; `direct`: “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.”
- `demo-oer-2` / `oer2-p2`; Results; `direct`: “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2.”

## q2: Compare all three papers' experimental statements, metrics, and conditions on NiFe-LDH without averaging values.

- **Type**: `compare`
- **Status**: **answered**
- **Summary**: Comparison status 'cross_source' across 3 source(s) [demo-oer-1, demo-oer-2, demo-oer-3] with 9 statement match(es); statements remain source-scoped. Highlights: NiFe-LDH --outperforms--> RuO2 (cond: OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV); author_result; [demo-oer-1/oer1-p2]); NiFe-LDH --applied_to--> Oxygen Evolution Reaction (cond: 1 M KOH, 25 °C; author_result; [demo-oer-1/oer1-p2]); NiFe-LDH --outperforms--> RuO2 (cond: 1 M KOH, 60 °C, 10 mA cm-2 (215 mV); author_result; [demo-oer-2/oer2-p2]); NiFe-LDH --applied_to--> Oxygen Evolution Reaction (cond: 1 M KOH, 60 °C; author_result; [demo-oer-2/oer2-p1]). Related flags: 2 conflict(s), 0 uncertainty record(s).
- **Parameters**: `{"node": "p1-nife"}`
- **Supporting Sources**: demo-oer-1, demo-oer-2, demo-oer-3
- **Evidence Strength Breakdown**: `{"direct": 8}`

```mermaid
flowchart LR
  p1_nife["NiFe-LDH (p1-nife)"]
  p1_oer["Oxygen Evolution Reaction (p1-oer)"]
  p1_ruo2["RuO2 (p1-ruo2)"]
  p2_sc["spin coating (p2-sc)"]
  p3_res_285["285 mV overpotential (commercial NiFe-LDH, 25 °C) (p3-res-285)"]
  p1_nife -->|"outperforms [demo-oer-1]"| p1_ruo2
  p1_nife -->|"applied_to [demo-oer-1]"| p1_oer
  p1_nife -->|"outperforms [demo-oer-2]"| p1_ruo2
  p1_nife -->|"applied_to [demo-oer-2]"| p1_oer
  p2_sc -->|"applied_to [demo-oer-2]"| p1_nife
  p1_nife -->|"has_result [demo-oer-3]"| p3_res_285
```

### Match 1

- `p1-e1` **NiFe-LDH** — `outperforms` → **RuO2**; conditions: OER, 1 M KOH, 25 °C, 10 mA cm-2 (240 mV vs 290 mV); claim: `author_result`; evidence: `direct`.

### Match 2

- `p1-e2` **NiFe-LDH** — `applied_to` → **Oxygen Evolution Reaction**; conditions: 1 M KOH, 25 °C; claim: `author_result`; evidence: `direct`.

### Match 3

- `p2-e1` **NiFe-LDH** — `outperforms` → **RuO2**; conditions: 1 M KOH, 60 °C, 10 mA cm-2 (215 mV); claim: `author_result`; evidence: `direct`.

### Match 4

- `p2-e2` **NiFe-LDH** — `applied_to` → **Oxygen Evolution Reaction**; conditions: 1 M KOH, 60 °C; claim: `author_result`; evidence: `direct`.

### Match 5

- `p2-e3` **spin coating** — `applied_to` → **NiFe-LDH**; conditions: film fabrication; claim: `author_result`; evidence: `direct`.

### Match 6

- `p3-e2` **NiFe-LDH** — `has_result` → **285 mV overpotential (commercial NiFe-LDH, 25 °C)**; conditions: 1 M KOH, 25 °C, commercial sample with carbonate poisoning; claim: `author_result`; evidence: `direct`.

### Match 7

- `p1-nife` **NiFe-LDH** (Material; concept)
- Attribute `overpotential_10mA` = **240 mV** (source: `demo-oer-1`; conditions: 1 M KOH, 25 °C, 10 mA cm-2)

### Match 8

- `p1-nife` **NiFe-LDH** (Material; concept)
- Attribute `overpotential_10mA` = **215 mV** (source: `demo-oer-2`; conditions: 1 M KOH, 60 °C, 10 mA cm-2)

### Match 9

- `p1-nife` **NiFe-LDH** (Material; concept)
- Attribute `overpotential_10mA` = **285 mV** (source: `demo-oer-3`; conditions: 1 M KOH, 25 °C, 10 mA cm-2 (commercial, carbonate poisoning))

**Comparison Status**: `cross_source` | Sources: `['demo-oer-1', 'demo-oer-2', 'demo-oer-3']` | Missing: `[]`

**Related Conflicts**:
- `x-homonym-sc` (identity; kept_distinct): Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2.
- `x-nife-overpotential` (numeric; both_retained): At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning).

**Supporting Quotations**:

- `demo-oer-1` / `oer1-p2`; Results; `direct`: “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER), lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.”
- `demo-oer-1` / `oer1-p2`; Results; `direct`: “NiFe-LDH single crystal (SC) outperforms RuO2 in oxygen evolution reaction (OER)”
- `demo-oer-2` / `oer2-p2`; Results; `direct`: “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2 and outperforms RuO2.”
- `demo-oer-2` / `oer2-p1`; Methods; `direct`: “We fabricated NiFe LDH films via spin coating (SC) for OER benchmarking.”
- `demo-oer-2` / `oer2-p1`; Methods; `direct`: “We fabricated NiFe LDH films via spin coating (SC)”
- `demo-oer-3` / `oer3-p1`; Results; `direct`: “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.”
- `demo-oer-1` / `oer1-p2`; Results; `direct`: “lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.”
- `demo-oer-2` / `oer2-p2`; Results; `direct`: “At 60 °C in 1 M KOH, the spin-coated NiFe LDH film reaches an overpotential of 215 mV at 10 mA cm-2”

## q3: Is there a directed 'increases' path from iron edge sites to OER, and what is its evidence strength?

- **Type**: `path`
- **Status**: **answered**
- **Summary**: Found 1 shortest path(s) (hop count: 1) across source(s) [demo-oer-1]. Highlights: iron edge sites --increases--> Oxygen Evolution Reaction (cond: alkaline operation (unverified hypothesis); author_hypothesis; [demo-oer-1/oer1-p3]).
- **Parameters**: `{"directed": true, "from": "p1-iron-sites", "predicate": "increases", "to": "p1-oer"}`
- **Supporting Sources**: demo-oer-1
- **Evidence Strength Breakdown**: `{"tentative": 1}`

```mermaid
flowchart LR
  p1_iron_sites["iron edge sites (p1-iron-sites)"]
  p1_oer["Oxygen Evolution Reaction (p1-oer)"]
  p1_iron_sites -->|"increases [demo-oer-1]"| p1_oer
```

### Match 1

- `p1-e4` **iron edge sites** — `increases` → **Oxygen Evolution Reaction**; conditions: alkaline operation (unverified hypothesis); claim: `author_hypothesis`; evidence: `tentative`.

**Supporting Quotations**:

- `demo-oer-1` / `oer1-p3`; Discussion; `tentative`: “We hypothesize that iron edge sites may increase OER turnover frequency under alkaline operation.”

## q4: Which homonym collisions, numeric discrepancies, and unresolved specimen identities exist across the 3 papers?

- **Type**: `conflicts_and_uncertainties`
- **Status**: **answered**
- **Summary**: Returned 6 conflict/uncertainty/unresolved-alignment record(s) across source(s) [demo-oer-1, demo-oer-2, demo-oer-3]. Highlights: [conflict:x-homonym-sc] Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2.; [conflict:x-nife-overpotential] At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (comm; [uncertainty:u001] Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession.; [uncertainty:u-catx-comp] Metal ratio and compositional formula for Catalyst-X are not reported in demo-oer-2 (oer2-.
- **Parameters**: `{}`
- **Supporting Sources**: demo-oer-1, demo-oer-2, demo-oer-3
- **Evidence Strength Breakdown**: `{"direct": 6}`

### Match 1

- **conflict**: `{"conflict_id": "x-homonym-sc", "kind": "identity", "description": "Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2.", "resolution": "kept_distinct", "related_node_ids": ["p1-sc", "p2-sc"], "related_edge_ids": [], "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "NiFe-LDH single crystal (SC)", "strength": "direct", "section": "Results", "locator_type": "jats_paragraph"}, {"source_id": "demo-oer-2", "paragraph_id": "oer2-p1", "quote": "via spin coating (SC)", "strength": "direct", "section": "Methods", "locator_type": "jats_paragraph"}]}`

### Match 2

- **conflict**: `{"conflict_id": "x-nife-overpotential", "kind": "numeric", "description": "At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning).", "resolution": "both_retained", "related_node_ids": ["p1-nife"], "related_edge_ids": [], "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.", "strength": "direct", "section": "Results", "locator_type": "jats_paragraph"}, {"source_id": "demo-oer-3", "paragraph_id": "oer3-p1", "quote": "commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.", "strength": "direct", "section": "Results", "locator_type": "jats_paragraph"}], "source_ids": ["demo-oer-1", "demo-oer-3"]}`

### Match 3

- **uncertainty**: `{"uncertainty_id": "u001", "kind": "unresolved_identity", "description": "Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession.", "source_ids": ["demo-oer-2", "demo-oer-3"], "paragraph_ids": ["oer2-p3", "oer3-p2"], "related_node_ids": ["p2-catx", "p3-catx"], "related_edge_ids": [], "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p3", "quote": "Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.", "strength": "direct", "section": "Methods", "locator_type": "jats_paragraph"}, {"source_id": "demo-oer-3", "paragraph_id": "oer3-p2", "quote": "An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.", "strength": "direct", "section": "Results", "locator_type": "jats_paragraph"}]}`

### Match 4

- **uncertainty**: `{"uncertainty_id": "u-catx-comp", "kind": "not_reported", "description": "Metal ratio and compositional formula for Catalyst-X are not reported in demo-oer-2 (oer2-p3) or demo-oer-3 (oer3-p2).", "source_ids": ["demo-oer-2", "demo-oer-3"], "paragraph_ids": [], "related_node_ids": ["p2-catx", "p3-catx"], "related_edge_ids": [], "evidence": []}`

### Match 5

- **alignment_boundary**: `{"alignment_id": "a005", "decision": "kept_distinct", "canonical_node_id": null, "member_node_ids": ["p1-sc", "p2-sc"], "candidate_node_ids": ["p1-sc", "p2-sc"], "rationale": "Homonym acronym collision: SC = single crystal (Sample) in Paper 1 vs spin coating (Method) in Paper 2.", "evidence": [{"source_id": "demo-oer-1", "paragraph_id": "oer1-p2", "quote": "NiFe-LDH single crystal (SC)", "strength": "direct", "section": "Results", "locator_type": "jats_paragraph"}, {"source_id": "demo-oer-2", "paragraph_id": "oer2-p1", "quote": "via spin coating (SC)", "strength": "direct", "section": "Methods", "locator_type": "jats_paragraph"}], "homonym_risk": true}`

### Match 6

- **alignment_boundary**: `{"alignment_id": "a009", "decision": "candidate_unresolved", "canonical_node_id": null, "member_node_ids": ["p2-catx", "p3-catx"], "candidate_node_ids": ["p2-catx", "p3-catx"], "rationale": "Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession.", "evidence": [{"source_id": "demo-oer-2", "paragraph_id": "oer2-p3", "quote": "Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.", "strength": "direct", "section": "Methods", "locator_type": "jats_paragraph"}, {"source_id": "demo-oer-3", "paragraph_id": "oer3-p2", "quote": "An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.", "strength": "direct", "section": "Results", "locator_type": "jats_paragraph"}]}`

**Related Conflicts**:
- `x-homonym-sc` (identity; kept_distinct): Acronym SC denotes 'single crystal' in demo-oer-1 and 'spin coating' in demo-oer-2.
- `x-nife-overpotential` (numeric; both_retained): At 25 °C in 1 M KOH, demo-oer-1 reports 240 mV (single crystal) vs demo-oer-3 285 mV (commercial, carbonate poisoning).

**Related Uncertainties**:
- `u001` (unresolved_identity): Both papers mention 'Catalyst-X' without disclosing metal ratio or batch accession.
- `u-catx-comp` (not_reported): Metal ratio and compositional formula for Catalyst-X are not reported in demo-oer-2 (oer2-p3) or demo-oer-3 (oer3-p2).

**Supporting Quotations**:

- `demo-oer-1` / `oer1-p2`; Results; `direct`: “NiFe-LDH single crystal (SC)”
- `demo-oer-2` / `oer2-p1`; Methods; `direct`: “via spin coating (SC)”
- `demo-oer-1` / `oer1-p2`; Results; `direct`: “lowering the overpotential to 240 mV at 10 mA cm-2 in 1 M KOH at 25 °C.”
- `demo-oer-3` / `oer3-p1`; Results; `direct`: “commercial NiFe-LDH shows a higher overpotential of 285 mV at 10 mA cm-2 in 1 M KOH at 25 °C due to carbonate poisoning.”
- `demo-oer-2` / `oer2-p3`; Methods; `direct`: “Reference sample Catalyst-X was also screened without disclosing its exact metal ratio.”
- `demo-oer-3` / `oer3-p2`; Results; `direct`: “An auxiliary specimen named Catalyst-X was tested for OER, though no compositional formula was supplied.”

## q5: Is a direct 'contradicts' relation reported between NiFe-LDH and RuO2?

- **Type**: `relation`
- **Status**: **not_reported_in_supplied_corpus**
- **Summary**: Not reported in the supplied corpus (searched sources: demo-oer-1, demo-oer-2, demo-oer-3).
- **Parameters**: `{"object": "p1-ruo2", "predicate": "contradicts", "subject": "p1-nife"}`
- **Supporting Sources**: none matched
