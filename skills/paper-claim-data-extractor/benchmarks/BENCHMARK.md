# Local Synthetic Ablation Benchmark — `paper-claim-data-extractor` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` execute on the synthetic demo in `examples/minimal-demo/`. They verify extraction guardrail sensitivity and do not represent official platform hidden cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Dropped requested `field_id` (`F04` omitted) | `target_fields_100pct_coverage = WARN` |
| P2 | Absent field (`not_reported`) filled with `scalar=0` | `absent_field_not_zero_guard = WARN` |
| P3 | Reported numeric field stripped of `experimental_condition` | `condition_context_binding = WARN` |
| P4 | Altered scalar (`2.70` vs verbatim `2.68`) | `scalar_numeric_fidelity = WARN` |
| P5 | Hedged speculative quote (`"suggest ... may"`) labeled `explicit_conclusion` | `epistemic_claim_type_calibration = WARN` |
| P6 | `source_conflict` missing `conflict_detail` | `source_conflict_disclosure = WARN` |
