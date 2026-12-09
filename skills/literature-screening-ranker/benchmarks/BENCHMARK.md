# Local Synthetic Ablation Benchmark — `literature-screening-ranker` v1.0.0

> Notice: All probes in `benchmarks/run_ablation.py` run on the synthetic 6-record demo in `examples/minimal-demo/`. They verify deterministic guardrail effectiveness and do not represent official platform hidden cases or benchmark scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Dropped record (`REC-06` omitted from `screened_records[]`) | `all_records_screened_100pct = WARN` |
| P2 | Incoherent 3-axis label (`decision="include"` + `relevance="irrelevant"`) | `canonical_3axis_taxonomy = WARN` |
| P3 | Drifted manual `total_score` (`0.99` vs weighted `0.8875`) | `deterministic_score_and_tiebreak = WARN` |
| P4 | Unresolved preprint duplicate (`duplicate_resolutions=[]` + `REC-02` kept active) | `duplicate_preprint_dedup_linkage = WARN` |
| P5 | Ignored conflicting-opinion fixture (`conflict_adjudications=[]`) | `conflicting_opinion_adjudication = WARN` |
| P6 | Unnegated overclaim (`"live PubMed search confirmed 100% global recall"`) | `finite_snapshot_no_overclaim = WARN` |
