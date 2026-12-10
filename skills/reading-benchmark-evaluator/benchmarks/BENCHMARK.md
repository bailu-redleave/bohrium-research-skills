# Deterministic Benchmark-Governance Ablation Suite (`reading-benchmark-evaluator`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Incomplete 0/1/2 Rubric Caught**: Removing level `"1"` from `scoring_rubric_0_1_2` -> `item_cards_and_012_rubrics = WARN`.
2. **Fabricated Evidence Quote Caught**: Supplying a reference quote absent from `source_excerpt_table.md` -> `source_quote_grounding = WARN`.
3. **Out-of-Range Score Caught**: Recording `score_0_1_2 = 3` (outside `{0, 1, 2}`) -> `scorecard_012_traceability = WARN`.
4. **Aggregate Math Drift Caught**: Reporting `reported_total_score = 7` when exact item sum is `5` -> `aggregate_arithmetic_exact = WARN`.
5. **Unlogged Failure Case Caught**: Dropping sub-perfect `ITEM_03` (`score=0`) from `failure_cases[]` -> `failure_cases_and_version_diff = WARN`.
6. **Unnegated Synthetic-Checker / PDF-Gold Overclaim Caught**: Claiming `"synthetic checker logs are official DSH scores and PDF-pixel gold verified"` -> `no_benchmark_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
