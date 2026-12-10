---
name: experimental-plan-selector
description: Aligned side-by-side experimental plan comparison and defensible selection across 5 standardized dimensions (objective fit, feasibility/resources, full-lifecycle cost/schedule, risk/fallback, evidence strength) with hard-constraint elimination gates, one-time vs per-run cost arithmetic, sensitivity analysis, and explicit rejection rationales. Use when comparing multiple candidate experimental routes under shared budget, schedule, equipment, and parameter constraints.
---

# Experimental Plan Selector (`v1.0.0`)

Put multiple candidate experimental plans onto one aligned comparison matrix — separating one-time vs per-run costs and full-lifecycle schedule delays, enforcing hard-constraint elimination gates, verifying weighted scores and sensitivity flips, and defending both the chosen route and every rejected route.

## Fast 2-Step Workflow

### Step 1: Inventory Sources, Contracts & Candidate Plans (`init`)

```bash
python3 /skills/weekly-skill/scripts/selector_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Extract every versioned candidate plan, hard budget/deadline cap, prospective pricing/booking contract, finite parameter domain, and required `output_contract` key in `/input/case.json`.

### Step 2: Populate Aligned Selection Spec & Build Verified Bundle (`build`)

Update `/app/work/selection-spec.starter.json` -> `/app/work/selection-spec.json`:
- **`criteria_weights`**: Five non-negative weights summing to `1.0` (`objective_fit`, `feasibility_and_resources`, `cost_and_schedule`, `risk_and_fallback`, `evidence_strength`).
- **`hard_constraints`**: Exact `budget_cap` and `deadline_hours` from the input contract.
- **`candidate_plans[]`**: Evaluate EVERY candidate on identical aligned fields:
  - `eligibility_status`: `eligible`, `conditionally_eligible`, or `eliminated_by_hard_constraint` (mandatory if exceeding budget/deadline cap or parameter domain)
  - `dimensions{}`: All 5 required dimensions with numeric `score` and `evidence_source`
  - `cost_breakdown`: `one_time_cost`, `per_run_cost`, `runs_count` matching `reported_total_cost`
  - `schedule_breakdown_hours`: `prep_hours`, `booking_wait_hours`, `execution_hours`, `assay_hours`, `rework_buffer_hours` matching `reported_total_hours`
  - `parameter_checks[]`, `reported_weighted_score`, and concrete `rejection_reason` for every non-selected plan
- **`selected_plan_id`** & **`selection_rationale`**: Pick the defensible eligible winner (or `"NONE_ALL_INFEASIBLE"` if every candidate fails hard constraints).
- **`sensitivity_scenarios[]`**, **`evidence_quotes[]`**, and **`contract_fields`**: State what weight/budget shift flips the selection, anchor verbatim quotes, and populate custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/selector_engine.py build \
  --spec /app/work/selection-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Resolve any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Comparison & Selection Discipline

1. **Identical Cross-Plan Schema**: Every candidate must be scored on the exact same 5 dimensions with source citations — never compare plans with asymmetric prose.
2. **Hard-Constraint Elimination First**: Never select a plan that violates budget, deadline, equipment availability, or finite parameter bounds; escalate transparently as `NONE_ALL_INFEASIBLE` when zero candidates survive.
3. **Full-Lifecycle Arithmetic**: Count one-time setup + per-run consumables AND sample prep + booking queue + execution + assay + rework buffer.
4. **Prospective Scenario Honesty**: Planning scenarios are not claimed as actual executed labs, live vendor quotes, formal safety approvals, or measured future responses.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with aligned plans, reconciled math, winner, rejection reasons, sensitivity scenarios, and scorecard)
- `selection-report.md`, `comparison-matrix.csv`, `decision-scorecard.json`, `operations-log.json`, `validation.json`
- Standalone `verify_selection.py` (re-checks weights, arithmetic, hard-constraint elimination, and input SHA-256 immutability)

In your final reply, concisely present the aligned comparison table, hard-constraint eliminations, selected plan and defense, explicit rejection reasons for alternatives, sensitivity flip point, prospective caveats, and `/app/output/` deliverables.
