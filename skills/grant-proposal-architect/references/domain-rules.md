# Seven-Element Grant Drafting, Alignment & Attribution Rules

## 1. Seven Mandatory Elements (`seven_elements`)

1. `rationale` (*立项依据*): Articulate domain state, specific scientific bottleneck, why now, and why the proposed approach addresses it — grounded in supplied literature rather than slogan stacking.
2. `scientific_questions` (*科学问题*): Converge broad interest into bounded, testable, decomposable scientific questions.
3. `research_objectives` (*研究目标*): Numbered, verifiable objectives (`OBJ_01`, `OBJ_02`, ...).
4. `research_content` (*研究内容*): Concrete work packages (`CNT_01`, `CNT_02`, ...) matching objectives.
5. `innovation_points` (*创新点*): Structured comparisons (`prior_work_baseline` + `concrete_delta`); zero unverifiable buzzwords ("国际领先", "国内首创", "填补空白", "first ever", "world-leading").
6. `technical_route` (*技术路线*): Actionable steps (`RT_01`, `RT_02`, ...) stating inputs, methods, outputs, milestones, and risk fallbacks.
7. `research_foundation_and_feasibility` (*研究基础与可行性*): Capability -> Evidence -> Link-to-Study chain explicitly separating `completed` vs `proposed` work and external literature vs missing real-applicant evidence.

## 2. Attribution & Scope Integrity

- `/input/organizer-workorder.json` specifies writing & consistency constraints for the evaluation task — it is **not** a real funding agency official policy document.
- Supplied source papers belong to their **external authors** (`attribution_owner = "external_author_source"`). Never attribute external published results to the applicant.
- Real applicant track record, institutional approvals, lab instruments, and unpublished pilot data absent from `/input/` MUST be labeled `missing_applicant_evidence` and enumerated in `applicant_confirmations_required[]`.
