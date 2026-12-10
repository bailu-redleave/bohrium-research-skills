# Domain Rules — Aligned Experimental Plan Comparison & Choice

## 1. Five Standardized Comparison Dimensions

Every candidate plan must be scored on the exact same 5 dimensions with traceable `evidence_source`:
1. `objective_fit`: Ability to test the target hypothesis cleanly with proper controls.
2. `feasibility_and_resources`: In-house availability, booking queue, consumables lead time, operator skills, and safety approval path.
3. `cost_and_schedule`: Full-lifecycle cost (`one_time_cost + per_run_cost * runs_count`) and full-lifecycle time (`prep + booking_wait + execution + assay + rework_buffer`).
4. `risk_and_fallback`: Concrete failure triggers, consequence severity, mitigation, and fallback path.
5. `evidence_strength`: Grounding in literature, equipment manuals, pre-experiment data, or historical logs.

## 2. Hard-Constraint Elimination & Selection Rules

- Hard constraints (`budget_cap`, `deadline_hours`, unavailable mandatory equipment, out-of-domain parameters) eliminate candidates before weighted ranking (`eliminated_by_hard_constraint`).
- If all candidates are eliminated, set `selected_plan_id = "NONE_ALL_INFEASIBLE"` and propose concrete redesign/escalation paths.
- Every non-selected plan must have an explicit, factual `rejection_reason`.
- Prospective planning scenarios are never claimed as actual executed labs, live vendor quotes, formal safety approvals, or measured future responses.
