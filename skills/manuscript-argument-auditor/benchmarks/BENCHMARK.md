# Local Synthetic Ablation Benchmark — `manuscript-argument-auditor` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` execute on the synthetic manuscript in `examples/minimal-demo/`. They verify deterministic audit guardrail sensitivity and do not represent official platform hidden cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Cross-section inconsistency missing second anchor (`counter_quote=""`) | `sentence_level_and_dual_anchor_loc = WARN` |
| P2 | Missing `severity_justification` (flat uncalibrated severity) | `calibrated_severity_justification = WARN` |
| P3 | Generic vague revision (`"建议加强逻辑"`) | `actionable_sentence_revision = WARN` |
| P4 | Missing `false_positive_check` | `anti_false_positive_check = WARN` |
| P5 | Fabricated primary quote absent from manuscript | `quote_grounding_5level = WARN` |
| P6 | Missing facet status in `facet_statuses` | `six_facet_review_coverage = WARN` |
