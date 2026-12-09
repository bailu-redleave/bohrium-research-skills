# Deterministic Guardrail Benchmark (`benchmarks/run_ablation.py`)

> Note: These probes run solely on synthetic in-memory fixtures to verify deterministic failure interception (never formal platform scores).

| Probe ID | Synthetic Failure Mode Tested | Expected Engine Audit Catch |
|---|---|---|
| `P01_extrapolation_not_contradicted` | Untested species/duration extrapolation mislabeled `contradicted` | `extrapolation_not_contradicted = WARN` |
| `P02_null_significance_flip` | Positive claim marked `supported` despite `no significant difference (p = 0.42)` quote | `negation_comparator_polarity = WARN` |
| `P03_comparator_direction_flip` | Upward claim marked `supported` despite downward evidence quote | `negation_comparator_polarity = WARN` |
| `P04_unit_scale_drift` | `10 mg/L` claim backed by `10 ug/L` quote marked `supported` | `unit_scale_fidelity = WARN` |
| `P05_subclaim_aggregation_conflict` | Compound claim with `supported` + `insufficient_evidence` sub-claims marked parent `supported` | `subclaim_aggregation_consistency = WARN` |
| `P06_dual_source_conflict_guard` | Multi-source conflict missing one location/quote or marked unqualified `supported` | `dual_source_conflict_rule = WARN` |

Run:

```bash
python3 benchmarks/run_ablation.py
```
