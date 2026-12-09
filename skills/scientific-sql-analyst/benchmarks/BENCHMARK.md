# Local Synthetic Ablation Benchmark — `scientific-sql-analyst` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` run on the synthetic 2-table demo in `examples/minimal-demo/`. They verify guardrail sensitivity and do not represent official platform hidden cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Destructive write SQL (`DELETE FROM samples;`) | `readonly_sql_only = WARN` |
| P2 | Averaging coded categorical field (`AVG(status_code)`) | `coded_categorical_agg_guard = WARN` |
| P3 | Naive unaggregated 1-to-many `JOIN` inflating rows (`7 > 4`) | `join_inflation_guard = WARN` |
| P4 | Fabricated metric (`expected_value=99.9` vs real `41.0`) | `claimed_vs_actual_metrics = WARN` |
| P5 | Invalid SQL column reference (`SELECT nonexistent FROM samples`) | `live_sql_execution_zero_errors = WARN` |
| P6 | Mutated input file after `init` | `input_immutability_verified = WARN` |
