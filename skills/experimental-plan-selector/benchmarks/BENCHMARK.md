# Deterministic Plan-Selection Ablation Benchmark (`experimental-plan-selector`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Unnormalized Weights Caught**: Setting `criteria_weights` sum to `1.15` -> `criteria_weights_normalized = WARN`.
2. **Hard-Constraint Violation Not Eliminated / Selected Caught**: Marking over-budget `Route_C` (`7300 > 5000`) as `eligible` -> `hard_constraint_elimination_gate = WARN`.
3. **Weighted Score Arithmetic Drift Caught**: Reporting `reported_weighted_score = 99.0` when computed score is `85.0` -> `lifecycle_cost_time_score_math = WARN`.
4. **Missing Rejection Rationale Caught**: Leaving `Route_A.rejection_reason` empty -> `explicit_rejection_rationales = WARN`.
5. **Missing Sensitivity Analysis Caught**: Setting `sensitivity_scenarios = []` -> `aligned_five_dim_schema = WARN`.
6. **Unnegated Planning Overclaim Caught**: Claiming `"actual commercial vendor quote and measured future response"` -> `no_planning_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
