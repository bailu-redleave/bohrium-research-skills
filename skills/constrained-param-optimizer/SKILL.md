---
name: constrained-param-optimizer
description: Constrained experimental parameter optimization and versioned candidate-plan refinement across finite parameter domains, prospective resource/price/booking contracts, budget and deadline caps, confounder-mapped controls, sensitivity/trade-off evaluation, and quantitative stop-loss fallbacks. Compares v1/v2/v3 candidate parameterizations deterministically without claiming actual lab execution, live vendor quotes, formal safety approvals, or measured future responses. Use when optimizing experimental parameters under real resource and operating constraints.
---

# Constrained Experimental Parameter Optimizer (`v1.0.0`)

Optimize experimental parameters and refine versioned candidate protocols (`v1 -> v2 -> v3`) strictly inside finite operating domains `[min_allowed, max_allowed]` and prospective resource/price/booking contracts — verifying exact budget/schedule arithmetic, confounder-mapped controls, sensitivity trade-offs, and concrete stop-loss fallbacks.

## Fast 2-Step Workflow

### Step 1: Inventory Sources, Parameter Domains & Resource/Booking Contracts (`init`)

```bash
python3 /skills/weekly-skill/scripts/plan_gen_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Extract the optimization objective(s), finite parameter bounds (`[min_allowed, max_allowed]`), prospective resource/price/booking contracts, budget and deadline caps, the 3 versioned candidate plans (`v1`/`v2`/`v3`), and `/input/case.json` `output_contract`.

### Step 2: Populate Constrained Optimization Spec & Build Verified Bundle (`build`)

Update `/app/work/plan-spec.starter.json` -> `/app/work/plan-spec.json`:
- **`parameter_domains[]`**: Record every tuned parameter with `target_value` strictly inside `[min_allowed, max_allowed]` and grounded `basis_source` (`equipment_manual`, `pilot_data`, `literature`, `resource_contract`).
- **`candidate_plan_comparison[]`** & **`booking_constraints[]`**: Compare all 3 versioned candidate parameterizations (`v1`/`v2`/`v3` total cost, hours, booking-slot feasibility, and out-of-domain violations -> `candidate-plans-comparison.csv`), documenting every trim/trade-off in **`revision_deltas[]`**.
- **`hypotheses_and_variables[]`**, **`controls[]`**, **`equipment_and_materials[]`**: Operationalize response/control variables, map controls to confounders, and bind real equipment specs.
- **`protocol_steps[]`** & **`cost_items[]`**: Reconcile exact step hours (`sum == reported_total_hours <= deadline_hours`) and itemized costs (`sum == reported_total_cost <= budget_cap`).
- **`risk_and_fallbacks[]`**, **`evidence_quotes[]`** & **`contract_fields`**: Define quantitative `stop_loss_criterion` and non-vague `fallback_path`, ground key quotes verbatim via `snap_quote_5level`, list `expert_confirmations_required[]`, and populate custom contract keys.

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

## Non-Negotiable Optimization Discipline

1. **Strict Finite Feasible Region**: Every optimized `target_value` MUST lie inside `[min_allowed, max_allowed]`; document every trimmed boundary violation cleanly in `revision_deltas[]`.
2. **Closed Budget, Schedule & Booking Math**: Reconcile itemized costs (`<= budget_cap`) and step durations (`<= deadline_hours`) deterministically across candidate plans.
3. **Confounder Controls & Quantitative Stop-Loss**: Never drop essential controls to save cost; specify measurable failure triggers and fallbacks.
4. **Prospective Scenario Honesty**: Never claim optimized scenarios as executed lab runs, live vendor quotes, formal EHS/IRB approvals, or measured future responses.

## Deliverables Under `/app/output/`

- `result.json`, `plan-design-report.md`, `protocol-schedule.csv`, `candidate-plans-comparison.csv`, `plan-budget-and-domains.json`, `operations-log.json`, `validation.json`, and standalone `verify_plan_design.py`

In your final reply, concisely present the optimal feasible parameter set, `v1/v2/v3` comparison and trade-off deltas, reconciled cost/hours/booking feasibility, stop-loss fallbacks, required expert sign-offs, and `/app/output/` deliverables.
