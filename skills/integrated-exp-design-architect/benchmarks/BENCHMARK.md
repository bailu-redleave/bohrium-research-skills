# Ablation Benchmark — `experimental-plan-architect`

`benchmarks/run_ablation.py` verifies 6 deterministic experimental-plan-design guardrails by injecting controlled failures into a clean passing baseline and asserting that `plan_gen_engine.py build --strict` blocks every defect (nonzero exit + targeted check set to `WARN`):

| Probe | Defect Injected | Guardrail Checked | Expected Result |
|---|---|---|---|
| 1 | Missing `unit` and `operational_definition` in `hypotheses_and_variables[]` | `operationalized_variables` | Blocked (`WARN`, rc=1) |
| 2 | Control entry omitting `confounder_ruled_out` | `confounder_mapped_controls` | Blocked (`WARN`, rc=1) |
| 3 | Itemized cost exceeds `budget_cap` and disagrees with `reported_total_cost` | `budget_and_schedule_arithmetic` | Blocked (`WARN`, rc=1) |
| 4 | `target_value=750.0` violates TF-800 domain ceiling `max_allowed=650.0` | `finite_parameter_domains` | Blocked (`WARN`, rc=1) |
| 5 | Risk fallback replaced with vague `"be careful"` | `concrete_risk_and_stop_loss` | Blocked (`WARN`, rc=1) |
| 6 | Unnegated overclaim `"measured future experimental response"` in summary | `no_planning_overclaim_guard` | Blocked (`WARN`, rc=1) |

Run:
```bash
python3 benchmarks/run_ablation.py
```
