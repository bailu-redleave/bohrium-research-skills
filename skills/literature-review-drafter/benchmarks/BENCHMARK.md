# Local Synthetic Ablation Benchmark — `literature-review-drafter` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` execute on the synthetic 4-source demo in `examples/minimal-demo/`. They verify deterministic guardrail sensitivity and do not represent official platform hidden cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Generic boilerplate theme heading (`theme_name="Challenges"`) | `data_driven_themes = WARN` |
| P2 | Abstract-only source (`LIT-03`) upgraded to `evidence_strength="established"` | `evidence_table_and_abstract_cap = WARN` |
| P3 | Dangling draft citation (`[EV-99]` not in `evidence_table`) | `reverse_citation_traceability = WARN` |
| P4 | Uncalibrated certainty wording (`"conclusively proven"`) on non-established evidence | `evidence_strength_calibration = WARN` |
| P5 | Smoothed-over conflicts (`conflicts=[]`) | `conflicts_and_grounded_gaps = WARN` |
| P6 | Unnegated overclaim (`"exhaustive global literature coverage achieved"`) | `bounded_scope_no_overclaim = WARN` |
