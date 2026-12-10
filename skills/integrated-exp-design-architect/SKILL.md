---
name: integrated-exp-design-architect
description: "Integrated source-grounded experimental design architect for prospective resource/price/booking contracts, 3 versioned candidate plans per case (v1/v2/v3), finite parameter domains, real cost/schedule arithmetic, confounder-mapped controls, and stop-loss fallbacks without claiming actual lab execution or safety approvals."
---

# Integrated Experimental Design Architect (`integrated-exp-design-architect` v1.0.0)

Generate and iteratively refine schedulable, constraint-bound experimental plans — replacing textbook generic workflows with operationalized variables, confounder-mapped controls, real equipment/budget/schedule arithmetic, finite parameter domains, and executable stop-loss fallbacks.

## Fast 2-Step Workflow

### Step 1: Inventory Sources, Resource Contracts & Draft Plans (`init`)

```bash
python3 /skills/weekly-skill/scripts/plan_gen_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Extract the scientific goal, prospective resource/price/booking contracts, budget and deadline caps, equipment operating domains, any draft candidate plans (`v1`/`v2`/`v3`), and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate 6-Pillar Plan Spec & Build Verified Bundle (`build`)

Update `/app/work/plan-spec.starter.json` -> `/app/work/plan-spec.json`:
- **`hypotheses_and_variables[]`**: Operationalize every independent, dependent, controlled, and confounding variable with `variable_name`, `role`, `operational_definition`, `measurement_method`, and `unit`.
- **`controls[]`**: Design `blank`, `positive`, `negative`, `dose_gradient`, or `baseline_comparator` controls explicitly stating `confounder_ruled_out`.
- **`equipment_and_materials[]`**: Bind steps to specific instrument models/ranges and reagent specs from the input contract (`substitutable: true/false`).
- **`protocol_steps[]`** & **`cost_items[]`**: Provide exact durations (`sum == reported_total_hours <= deadline_hours`) and itemized `qty * unit_cost` (`sum == reported_total_cost <= budget_cap`).
- **`parameter_domains[]`**: Ensure every `target_value` lies inside `[min_allowed, max_allowed]` with `basis_source` (`equipment_manual`, `pilot_data`, `literature`, or `resource_contract`).
- **`risk_and_fallbacks[]`**, **`candidate_plan_comparison[]`** & **`revision_deltas[]`**: Specify concrete failure modes, quantitative `stop_loss_criterion`, and non-vague `fallback_path` (never "be careful"), compare all 3 versioned candidate plans (`v1`/`v2`/`v3` cost, hours, booking-slot feasibility, and domain violations -> `candidate-plans-comparison.csv`), record explicit `revision_deltas[]`, and list `expert_confirmations_required[]`.
- **`evidence_quotes[]`** & **`contract_fields`**: Ground key verbatim source clauses and populate custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/plan_gen_engine.py build \
  --spec /app/work/plan-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Plan-Design Discipline

1. **Schedulable & Arithmetic-Closed**: Total itemized cost and total schedule hours must reconcile exactly and stay within `budget_cap` and `deadline_hours`.
2. **Every Parameter Inside Finite Domain**: Trim out-of-range parameters cleanly during refinement and document the change in `revision_deltas[]`.
3. **Confounder-Mapped Controls & Stop-Loss**: Every control names the confounder it eliminates; every risk names a concrete trigger and fallback.
4. **Prospective Scenario Honesty**: Planning scenarios are not claimed as actual executed labs, live vendor quotes, formal EHS/IRB approvals, or measured future responses.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with 6-pillar protocol, verified budget/schedule math, parameter bounds, revision deltas, and scorecard)
- `plan-design-report.md`, `protocol-schedule.csv`, `plan-budget-and-domains.json`, `operations-log.json`, `validation.json`
- Standalone `verify_plan_design.py` (re-checks arithmetic, parameter bounds, schedule steps, and input SHA-256 immutability)

In your final reply, concisely present the refined 6-pillar experimental protocol, reconciled cost and schedule vs caps, parameter bounds, risk stop-loss fallbacks, version revision deltas, required expert/EHS sign-offs, and `/app/output/` deliverables.

> **Organizer Scope Guard (challenge-a57a8549)**: Planning scenarios are strictly prospective: never claim actual lab runs, live vendor quotes, safety approvals, or measured future responses.
