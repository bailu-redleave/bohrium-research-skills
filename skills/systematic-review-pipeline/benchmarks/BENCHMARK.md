# Local Synthetic Ablation Benchmark — `systematic-review-pipeline` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` execute on the synthetic 5-record demo in `examples/minimal-demo/`. They verify PRISMA guardrail sensitivity and do not represent official platform hidden cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Bare keyword list without Boolean `AND`/`OR` operators | `structured_boolean_search_protocol = WARN` |
| P2 | PRISMA arithmetic drift (`claimed_prisma_counts.included_final=9` vs `2`) | `two_stage_screening_and_prisma_math = WARN` |
| P3 | Included study (`SR-03`) missing multi-dimension quality appraisal | `multi_dim_quality_appraisal = WARN` |
| P4 | Excluded record missing valid `exclusion_clause_id` | `two_stage_screening_and_prisma_math = WARN` |
| P5 | Synthesis claim citing unknown `[EV-99]` | `reverse_citation_traceability = WARN` |
| P6 | Unnegated live-DB / global-completeness overclaim | `bounded_scope_no_overclaim = WARN` |
