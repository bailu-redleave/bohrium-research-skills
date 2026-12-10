# Domain Rules — Experimental Plan Feasibility Review

## 1. Seven Mandatory Constraint Categories

1. `hypotheses_and_variables`: Testable hypothesis, independent/dependent/controlled variables, primary readout.
2. `control_groups`: Positive, negative, blank, or baseline controls and blinding/randomization requirements.
3. `equipment_and_materials`: Instrument model/accuracy/accessories, reagents, consumables, lead times, and 4-state availability (`available_in_house`, `outsourceable`, `procurement_required`, `unavailable`).
4. `time_and_cost`: Itemized `qty * unit_cost` sum vs budget cap; step-by-step instrument/operator/wait/assay turnaround hours vs deadline cap.
5. `parameter_domains`: Finite operating ranges (`[min_allowed, max_allowed]`) checked numerically against safety/equipment limits.
6. `risk_and_exceptions`: Failure modes (equipment breakdown, lot variance, sample shortfall, out-of-spec readings) with concrete fallback and human-escalation triggers.
7. `ethics_and_safety`: Animal/human/biohazard/hazardous-chemical/personal-data approvals, required documents, and approval lead time.

## 2. Verdict & Prospective Scope Policy

- Allowed statuses per constraint: `pass`, `conditional_pass`, `fail`, `missing_in_plan_not_assumed_met`.
- Allowed overall verdicts: `feasible`, `conditionally_feasible`, `infeasible`, `insufficient_information`.
- A plan with ANY `fail` or `missing_in_plan_not_assumed_met` constraint, budget overrun, deadline overrun, or out-of-domain parameter MUST NOT be labeled unconditionally `feasible`.
- Prospective planning scenarios are never claimed as actual executed labs, live vendor quotes, formal safety/IRB sign-offs, or measured future responses.
