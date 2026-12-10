# Reviewer Guide — `constrained-param-optimizer` (`v1.0.0`)

1. **Bounded Parameter Optimization & 3-Version Comparison** (`scripts/plan_gen_engine.py`): Recomputes `sum(qty * unit_cost)` and `sum(duration_hours)` against prospective `budget_cap`, `deadline_hours`, and `booking_constraints[]`, emitting `candidate-plans-comparison.csv` across `v1/v2/v3`.
2. **Prospective Planning Honesty**: Blocks claiming actual lab execution, vendor quotes, safety approvals, or measured future responses.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
