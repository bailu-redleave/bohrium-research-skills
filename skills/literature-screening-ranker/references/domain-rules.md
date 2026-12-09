# 文献筛选、去重与可解释排序领域规范（Domain Rules）

## 1. 三轴正交标签体系

| 轴 | 允许值 | 判定条件 |
|---|---|---|
| `decision` | `include` / `maybe` / `exclude` | 纳入复核前列 / 信息不足或分歧待人工复核 / 明确排除 |
| `relevance` | `direct` / `indirect` / `irrelevant` | 直接命中核心问题与对象 / 仅部分相关或提供背景方法 / 词面误命中或完全偏题 |
| `tier` | `core_evidence` / `method_reference` / `background` / `duplicate_superseded` / `excluded_noise` | 核心实证主证据 / 方法或工具参考 / 背景综述 / 重复或被正式版替代的预印本 / 排除噪声 |

### 强制一致性约束
- `decision = include` 不可搭配 `relevance = irrelevant`、`tier = excluded_noise` 或 `tier = duplicate_superseded`。
- `decision = exclude` 不可搭配 `tier = core_evidence`。
- 含非空 `duplicate_of` 的重复/预印本记录不可标 `decision = include`（避免同一研究重复计证）。

## 2. 确定性加权打分与 7 级平局裁决

- 默认权重（可按案例要求在 `scoring_weights` 覆盖，`build` 自动归一化）：
  - `rq_match`: `0.35`（研究问题与结局指标匹配度）
  - `method_population_fit`: `0.25`（研究设计、人群/实验对象或条件契合度）
  - `evidence_quality`: `0.25`（原始实证深度、数据完整度与可核验性）
  - `recency_scope_fit`: `0.15`（时间范围、版本权威性与场景适配度）
- 确定性排序键（升序比较）：
  1. `-decision_priority` (`include=3 > maybe=2 > exclude=1`)
  2. `-non_duplicate_flag` (`tier != duplicate_superseded` 优先)
  3. `-computed_score`（加权总分降序）
  4. `-relevance_priority` (`direct=3 > indirect=2 > irrelevant=1`)
  5. `-metadata_complete_flag`（摘要/年份完整优先于缺失）
  6. `-publication_year`（较新发表年份优先）
  7. `record_id`（字典序保证完全可复现）
- 同分（`|score_a - score_b| <= 0.001`）自动输出 `tie_break_reason` 供人工复核。

## 3. 重复、预印本与分歧意见夹具处置

1. **预印本 vs 正式发表**：DOI 相同或归一化标题相似度 `>= 0.88` 时，优先保留同行评审正式发表版本；预印本或重复导出标为 `decision: "exclude"`、`tier: "duplicate_superseded"`、`duplicate_of: "<canonical_id>"` 并在 `duplicate_resolutions[]` 登记。
2. **分歧意见与合成夹具（如 `search09`）**：将输入中自带的分歧意见或合成重复导出显式登记在 `conflict_adjudications[]` 中，标注 `is_input_fixture: true`，按显式纳排标准裁定或升级 `maybe` 复核队列，绝不将其伪装为已完成的人工双盲评审结论。
3. **缺失元数据与有限快照守卫**：缺摘要或缺年份记录写入 `metadata_gaps` 并调低 `confidence`；严禁宣称实时数据库检索、全网 100% 召回或真实双盲人工筛选。
