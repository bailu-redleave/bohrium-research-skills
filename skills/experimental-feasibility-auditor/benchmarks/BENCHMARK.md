# Deterministic Feasibility-Audit Ablation Benchmark (`experimental-feasibility-auditor`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Missing Constraint Category Caught**: Dropping `ethics_and_safety` from a candidate plan -> `seven_constraint_coverage = WARN` and fails `--strict`.
2. **Missing-In-Plan Falsely Marked Feasible Caught**: Marking `plan_v1` unconditionally `feasible` while `control_groups` is `missing_in_plan_not_assumed_met` -> `verdict_and_missing_not_assumed_met = WARN`.
3. **Cost Arithmetic Mismatch Caught**: Reporting `reported_total_cost = 1999.0` when itemized `qty * unit_cost` sums to `2540.0` -> `cost_and_schedule_arithmetic = WARN`.
4. **Out-of-Domain Parameter Flagged**: Claiming `within_bounds = True` for `anneal_temp_c = 1150` against `[200, 1000]` -> `parameter_domain_bounds = WARN`.
5. **Conditional Verdict Without Executable Conditions Caught**: Setting `conditions_to_proceed = []` for a `conditionally_feasible` plan -> `verdict_and_missing_not_assumed_met = WARN`.
6. **Unnegated Planning Overclaim Caught**: Claiming `"formally approved by EHS with verified live vendor pricing"` -> `no_planning_overclaim_guard = WARN` (while negated prospective disclaimers pass).

Run:

```bash
python3 benchmarks/run_ablation.py
```
