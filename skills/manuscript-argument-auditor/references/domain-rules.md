# 论文逻辑与跨章节一致性审查规范（Domain Rules）

## 1. 主张角色分离（反误报核心）
- `author_claim`：本文作者提出的实证结论、机制断言或因果推断；
- `cited_prior_work`：作者转述的他人文献结果（不可判为本文作者自相矛盾）；
- `deliberate_control_or_baseline`：有意设置的阴性对照/基线条件；
- `explicit_hypothesis`：明确以假设/待检验形式提出的推测。

## 2. 四级可解释严重度标准
- `critical`：直接推翻或严重扭曲主结论，或导致核心结果不可复现（如主指标跨章节数值冲突、因果倒置核心断言）；
- `major`：显著削弱论证链或关键指标口径不统一，需补充证据或改写核心段落；
- `minor`：局部表述不够严谨、次要参数缺限定条件，易于文字修正；
- `advisory`：结构或可读性优化建议，不影响结论成立。

## 3. 双锚定与可执行修改
- 凡 `cross_section_inconsistency`，必须同时提供主位置 `quote` 与对立位置 `counter_location` + `counter_quote`（均经 5 级原文核验）。
- `actionable_revision` 须给出具体改写方向、需降级措辞或需补充的实验/统计证据，禁止空话。
