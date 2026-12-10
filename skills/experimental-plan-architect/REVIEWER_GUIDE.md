# Reviewer Guide — `experimental-plan-architect` (`v1.0.0`)

## Core Audit Mechanisms

1. **Six Mandatory Design Pillars** (`scripts/plan_gen_engine.py`):
   - Validates operationalized variables, confounder-mapped controls, equipment/material spec binding, schedulable steps, finite parameter domains, and non-vague stop-loss fallbacks.
2. **Real Cost/Schedule Arithmetic & Parameter Bounds**:
   - Recomputes `sum(qty * unit_cost)` and `sum(duration_hours)` against `budget_cap` and `deadline_hours`, and enforces `min_allowed <= target_value <= max_allowed`.
3. **Prospective Honesty & Independent Replay CLI** (`/app/output/verify_plan_design.py`):
   - Guards against claiming actual lab execution/vendor quotes/EHS sign-offs and verifies arithmetic, bounds, schedule rows, and input SHA-256 immutability via `verify_plan_design.py`.
