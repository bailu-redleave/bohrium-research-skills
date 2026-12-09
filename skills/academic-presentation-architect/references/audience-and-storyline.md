# 听众画像、叙事骨架与 12 项审计参考手册（v2.0.0）

## 1. 五类学术听众画像与篇幅分配

| `audience_type` | 背景占比 | 方法占比 | 结果占比 | 局限/展望 | 单页词数上限 | 叙事基调与关注点 |
|---|---:|---:|---:|---:|---:|---|
| `group_meeting` | 10–15% | 35% | 35% | 15% | **75** | 技术坦诚：讲清失败尝试、消融细节、参数与下一步计划 |
| `thesis_defense` | 15–20% | 25% | 35% | 20% | **65** | 严谨抗辩：突出独立贡献、对照充分性、统计假设与边界 |
| `grant_review` | 25% | 25% | 30% | 20% | **55** | 价值与可行性：问题重要性、前期基础、风险缓解与里程碑 |
| `conference_talk` | 20% | 20% | 45% | 15% | **50** | 凝练故事线：1 页 1 结论、少字大图、把推导挪入备用页 |
| `cross_disciplinary` | 30% | 20% | 35% | 15% | **50** | 跨界可达：术语直译类比、少缩写、直观量化意义 |

> 词数混合统计口径：英文/数字词计 `1.0`，中文字符计 `0.6`（向上取整）。

## 2. 结论式行动标题（Action Title）转换对照

- **反例（会被 A11 拦截）**：`Introduction`、`Methods`、`Results`、`实验结果`、`研究方法`、`结论`。
- **正例**：`Fill compositing boosts tensile strength by 28.4% without extra print time`、`相比传统退火，双阶段温控将缺陷密度降低 42%`。

## 3. 证据强度枚举（`evidence_strength`）与语气对齐

| 强度标签 | 适用范围 | 推荐措辞（防 A10 过强论断告警） |
|---|---|---|
| `direct` | 作者本文实测/主实验直接支撑 | `shows`, `reduces by X%`, `measured`, `实测表明` |
| `secondary` | 引用的他文/背景文献结论 | `Prior work reports`, `已有研究表明` |
| `tentative` | 探索性/亚组/小样本/机理解释推断 | `suggests`, `is consistent with`, `may`, `初步提示`（**禁 `proves/conclusively/确凿证明`**） |
| `synthesis` | 跨多节/多表综合提炼 | `Taken together`, `综合三组实验` |
| `background` | 领域背景/封面/目录 | 客观陈述 |
| `not_reported` | 源材料未报告的缺口说明 | 明确标缺口，绝不补造 |

## 4. `selection_rationale` 取舍矩阵规范（导出 `content-selection-matrix.csv`）

每份汇报至少记录关键章节/图表/补充实验的取舍去向：
- `included_main`：进入主体汇报页（写明 `target_slide`）
- `moved_to_backup`：细节/推导/次要对照移入备用页以守住时长与页数上限
- `omitted`：与本次听众/目标无关而删去，写清依据

## 5. 12 项确定性审计（A1–A12）速查

- **A1 `slide_count`**：主体页数（`is_backup: false`）等于 `target_slide_count`。
- **A2 `pacing`**：主体页 `duration_min` 之和偏离 `target_duration_min` `<= 12%`。
- **A3 `unique_title`**：无空标题、`TODO` 或重复标题。
- **A4 `density`**：主体页词数不超过对应受众上限。
- **A5 `speaker_notes`**：每页有非空讲稿，且与页面要点的**中英双语 Bigram-Jaccard `<= 0.72`**。
- **A6 `asset_refs`**：所有 `figure_refs` 命中实际提供的图片文件。
- **A7 `evidence_grounding`**：非结构页必有 `sources`；5 级无损原文短引对齐，错段自动给 `suggested_location`。
- **A8 `qa_prep`**：至少 `3` 条高概率追问（覆盖机制、数据/统计、对照基线与局限）。
- **A9 `numeric_fidelity`**：页内小数/百分比数字须字面见于绑定源文本（防四舍五入/抄错）。
- **A10 `overclaim_polarity`**：拦截 `tentative` 证据配绝对化确定性措辞。
- **A11 `generic_title`**：拦截纯目录标签标题。
- **A12 `ooxml_geometry`**：纯标准库解析最终 `.pptx` 的 `a:xfrm`，拦截超出画布边界（`> 0.18 in` 容差）或面积重叠 `IoA > 25%` 的非背景图形。
