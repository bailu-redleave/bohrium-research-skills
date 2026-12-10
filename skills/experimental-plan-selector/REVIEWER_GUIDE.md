# Reviewer Guide — `experimental-plan-selector` (`v1.0.0`)

## Core Audit Points

1. **Aligned 5-Dimension Matrix & Normalized Weighted Scoring** (`scripts/selector_engine.py`):
   - Requires identical 5 dimensions with source citations across all plans, checks `sum(criteria_weights) == 1.0`, and verifies `reported_weighted_score` against computed weighted sums.
2. **Full-Lifecycle Cost/Schedule Arithmetic & Hard-Constraint Elimination**:
   - Reconciles `one_time_cost + per_run_cost * runs_count` and `prep + booking_wait + execution + assay + rework_buffer`, checks finite parameter bounds, forces `eliminated_by_hard_constraint` on violations, and enforces `NONE_ALL_INFEASIBLE` when zero candidates survive.
3. **Explicit Rejection Rationales, Sensitivity & Replay CLI** (`/app/output/verify_selection.py`):
   - Requires non-empty `rejection_reason` for every non-selected plan and sensitivity flip scenarios, plus independent verification via `verify_selection.py`.
