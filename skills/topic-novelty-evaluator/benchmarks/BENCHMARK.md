# Local Synthetic Ablation Benchmark — `topic-novelty-evaluator` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` execute on the synthetic 3-source corpus in `examples/minimal-demo/`. They verify deterministic guardrail effectiveness and do not represent official platform hidden cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Missing falsification condition in `rq_decomposition` | `falsifiable_rq_5slots = WARN` |
| P2 | Dropped source from `source_screening[]` | `source_screening_100pct = WARN` |
| P3 | Contradictory novelty claim (`already_covered` + `novel_within_corpus`) | `novelty_boundary_taxonomy = WARN` |
| P4 | Unconditional `conditionally_feasible` verdict with empty `conditions_for_success[]` | `conditional_feasibility_audit = WARN` |
| P5 | Suppressed counter-evidence (`conflicting_evidence=[]`) | `counter_evidence_and_gaps = WARN` |
| P6 | Unnegated overclaim (`"global novelty proven and completed physical experiments confirmed"`) | `bounded_scope_no_overclaim = WARN` |
