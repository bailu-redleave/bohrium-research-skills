---
name: experimental-feasibility-auditor
description: Source-grounded experimental plan feasibility auditing across 7 mandatory constraints (hypotheses/variables, controls, equipment/materials, time/cost arithmetic, finite parameter domains, risks/exceptions, and ethics/safety), 4-state resource availability classification, versioned candidate plan comparison, and actionable go/conditional/no-go verdicts. Use when auditing whether candidate experimental protocols satisfy real equipment, pricing, booking, schedule, parameter-bound, and safety/ethics constraints.
---

# Experimental Feasibility Auditor (`v1.0.0`)

Audit versioned candidate experimental plans against real scientific sources and prospective resource/price/booking contracts — verifying exact cost and schedule arithmetic, finite parameter bounds, 4-state resource availability, and strict "missing in plan != satisfied" discipline.

## Fast 2-Step Workflow

### Step 1: Inventory Sources, Contracts & Candidate Plans (`init`)

```bash
python3 /skills/weekly-skill/scripts/feasibility_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/resource-inventory.csv`. Inspect every versioned candidate plan (`v1`/`v2`/`v3`), equipment/pricing/booking contract, budget and deadline cap, finite parameter domain, and required `output_contract` key in `/input/case.json`.

### Step 2: Populate Structured Feasibility Spec & Build Audited Bundle (`build`)

Update `/app/work/feasibility-spec.starter.json` -> `/app/work/feasibility-spec.json`:
- **`candidate_plans[]`**: Audit EVERY candidate plan version with:
  - `overall_verdict`: `feasible`, `conditionally_feasible`, `infeasible`, or `insufficient_information`
  - `conditions_to_proceed[]`: Concrete, executable prerequisites whenever verdict is not `feasible` (never vague "further review advised")
  - `constraints{}`: ALL 7 mandatory keys (`hypotheses_and_variables`, `control_groups`, `equipment_and_materials`, `time_and_cost`, `parameter_domains`, `risk_and_exceptions`, `ethics_and_safety`), each with `status` (`pass`, `conditional_pass`, `fail`, or `missing_in_plan_not_assumed_met`), `source_ref`, and `evidence_or_gap`
  - `cost_items[]` (`qty`, `unit_cost`), `reported_total_cost`, `budget_cap`; `schedule_steps[]` (`duration_hours`), `reported_total_hours`, `deadline_hours`
  - `parameter_checks[]` (`parameter`, `value`, `min_allowed`, `max_allowed`, `within_bounds`)
- **`resource_audit[]`**: Classify each required instrument/reagent/sample into exact 4-state availability: `available_in_house` (*已具备*), `outsourceable` (*可外协*), `procurement_required` (*需采购*), or `unavailable` (*不具备*).
- **`evidence_quotes[]`** & **`contract_fields`**: Anchor key contract/plan clauses verbatim from `/input/` and fill custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/feasibility_engine.py build \
  --spec /app/work/feasibility-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning (missing constraint category, arithmetic mismatch, bound violation, missing-as-pass contradiction, ungrounded quote, or overclaim) and rebuild.

## Non-Negotiable Feasibility Discipline

1. **Missing in Plan != Satisfied**: Never default omitted SOP, control, lead-time, or ethics/safety details to `pass`; mark `missing_in_plan_not_assumed_met` and withhold unconditional `feasible`.
2. **Verified Arithmetic & Bounds**: Every total cost, total schedule duration, and parameter domain check is recomputed deterministically; any over-budget, over-deadline, or out-of-domain parameter blocks unconditional `feasible`.
3. **Executable Conditions**: Every `conditionally_feasible` or `infeasible` verdict must list exact actionable remediation or human sign-off items.
4. **Prospective Scenario Honesty**: Planning scenarios are not claimed as actual executed labs, live commercial vendor quotes, signed EHS/IRB approvals, or measured future responses.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with 7-constraint verdicts, reconciled arithmetic/bounds, 4-state resource audit, grounded quotes, and scorecard)
- `feasibility-report.md`, `feasibility-matrix.csv`, `resource-cost-schedule.json`, `operations-log.json`, `validation.json`
- Standalone `verify_feasibility.py` (re-checks arithmetic sums, parameter bounds, 7-category matrix coverage, and input SHA-256 immutability)

In your final reply, concisely present the comparative verdict across all candidate plan versions, reconciled cost/schedule totals vs caps, parameter-domain findings, 4-state resource gaps, concrete conditions to proceed, prospective caveats, and `/app/output/` deliverables.
