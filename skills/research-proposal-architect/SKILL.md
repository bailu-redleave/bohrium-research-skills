---
name: research-proposal-architect
description: Constraint-bound 7-element research proposal and study plan drafting (known-unknown-to-be-verified background gap, falsifiable research questions, measurable objectives, dependency-mapped technical route, budget/timeline-reconciled stage plan, trigger-and-fallback risk register, and verifiable expected outcomes) with 1-to-1 element alignment closure, 5-level lossless quote grounding, and anti-hype epistemic discipline. Use when drafting or auditing thesis proposals, opening reports, and study plans from local research materials.
---

# Research Proposal & Study Plan Architect (`v1.0.0`)

Produce directly editable 7-element research proposals and study plans anchored strictly to `/input/` materials — closing the loop across research questions, measurable objectives, technical routes, resource/timeline milestones, concrete risk fallbacks, and expected outcomes without hype buzzwords, impossible schedules, or fabricated pilot/ethics proofs.

## Fast 2-Step Workflow

### Step 1: Inventory Guidelines, Pilot Data & Literature (`init`)

```bash
python3 /skills/weekly-skill/scripts/proposal_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Extract the topic scope, timeline horizon, budget/resource caps, pilot observations, literature citations, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate 7-Element Proposal Spec & Build Verified Bundle (`build`)

Update `/app/work/proposal-spec.starter.json` -> `/app/work/proposal-spec.json`:
- **`constraints`**: Record `horizon_months`, `budget_cap`, `reported_total_cost`, and `team_and_data_bounds` reconciled with `cost_items[]` (`sum == reported_total_cost <= budget_cap`).
- **`seven_elements`**: Complete all 7 mandatory sections:
  1. `background_and_gap` (`known`, `unknown`, `to_be_verified`, `prose_markdown`),
  2. `problem_definition[]` (1–3 focused, falsifiable questions),
  3. `research_objectives[]` (metric, threshold, sample/control, verification timepoint),
  4. `technical_route[]` (inputs, methods, outputs, dependencies, critical path),
  5. `stage_plan[]` (start/end months bounded by `horizon_months`),
  6. `risk_and_fallbacks[]` (categorized under `data_acquisition`, `method_feasibility`, `schedule`, `ethics_compliance`, each with concrete `trigger_signal`, non-vague `fallback_plan`, and `decision_point`),
  7. `expected_outcomes[]` (verifiable deliverables and acceptance criteria).
- **`alignment_matrix[]`**: Map EVERY `obj_id` 1-to-1 to valid `rq_id`, `route_step_ids[]`, `milestone_ids[]`, `outcome_id`, and `risk_ids[]`.
- **`proposal_draft_markdown`**: Provide a polished, directly editable sectioned proposal manuscript emitted to `/app/output/research-proposal-draft.md`.
- **`evidence_traceability[]`** & **`author_confirmations_required[]`**: Anchor every `verified_in_input` literature/pilot quote via `snap_quote_5level` and queue missing institutional/budget/ethics inputs for confirmation. Populate extra contract keys under **`contract_fields`**.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/proposal_engine.py build \
  --spec /app/work/proposal-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Proposal Discipline

1. **Editable Draft, Not Generic Advice**: Deliver a complete 7-element editable proposal (`research-proposal-draft.md`), never vague bullet outlines.
2. **Closed 1-to-1 Alignment & Feasible Math**: Every objective links to route steps, milestones, outcomes, and risks; milestone end months stay `<= horizon_months` and itemized costs stay `<= budget_cap`.
3. **Actionable Risk Triggers**: Every risk defines a measurable trigger signal, decision point, and concrete fallback (never "monitor closely" or "be careful").
4. **Zero Hype / Prospective Honesty**: Ban unnegated "first-ever/world-leading/填补空白" hype and never claim prospective plans as completed experiments or approved IRB/ethics clearances.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with 7 elements, reconciled budget/schedule, alignment matrix, grounded traceability, and scorecard)
- `research-proposal-draft.md`, `element-alignment-matrix.csv`, `stage-plan-and-budget.csv`, `risk-register.csv`, `evidence-traceability.json`, `operations-log.json`, `validation.json`
- Standalone `verify_research_proposal.py` (verifies draft presence, alignment & risk tables, and input SHA-256 immutability)

In your final reply, concisely present the 7-element study plan summary, 1-to-1 alignment matrix, timeline/budget closure, risk triggers & fallbacks, author confirmation items, and `/app/output/` deliverables.
