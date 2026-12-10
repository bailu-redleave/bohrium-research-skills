# Local Synthetic Ablation Benchmark — `evidence-linked-paper-qa` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` run on the synthetic 4-paragraph demo in `examples/minimal-demo/`. They verify deterministic guardrail sensitivity and do not represent official platform cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Omitted question (`Q3` dropped from `answers[]`) | `question_coverage_100pct = WARN` |
| P2 | Non-existent `paragraph_id` (`P999`) cited | `paragraph_id_validity = WARN` |
| P3 | Fabricated verbatim quote absent from cited paragraph | `quote_grounding_5level = WARN` |
| P4 | Altered numeric value (`98.1%` vs actual `94.6%`) in `reported` claim | `numeric_fidelity_reported = WARN` |
| P5 | `insufficient_evidence` status missing `unanswered_parts[]` | `answer_status_coherence = WARN` |
| P6 | Invalid claim `kind` (`"guess"`) | `claim_kind_enum = WARN` |
