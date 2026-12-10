# Reviewer Guide — `experimental-feasibility-auditor` (`v1.0.0`)

## Core Verification Mechanisms

1. **Seven Mandatory Constraints + Anti-Missing-As-Satisfied Guard** (`scripts/feasibility_engine.py`):
   - Checks every audited plan contains all 7 categories (`hypotheses_and_variables`, `control_groups`, `equipment_and_materials`, `time_and_cost`, `parameter_domains`, `risk_and_exceptions`, `ethics_and_safety`) and rejects marking any plan unconditionally `feasible` if any constraint is `fail` or `missing_in_plan_not_assumed_met`.
2. **Real Cost/Schedule Arithmetic & Finite Parameter-Domain Checking**:
   - Recomputes `sum(qty * unit_cost)` and `sum(duration_hours)` independently against budget/deadline caps and verifies every numeric parameter against `[min_allowed, max_allowed]`.
3. **Four-State Resource Taxonomy & Executable Conditions**:
   - Enforces `available_in_house` / `outsourceable` / `procurement_required` / `unavailable` and requires non-empty actionable `conditions_to_proceed[]` for every non-`feasible` verdict.
4. **Independent Replay Verification** (`/app/output/verify_feasibility.py`):
   - Re-checks all arithmetic totals, parameter bounds, 7-row-per-plan matrix coverage, and SHA-256 input immutability.
