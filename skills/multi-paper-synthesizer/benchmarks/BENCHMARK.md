# Deterministic Multi-Paper Synthesis Ablation Benchmark (`multi-paper-synthesizer`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Single-Paper Summary Rejected**: Restricting `comparison_matrix[]` to `doc_alpha` only -> `multi_doc_matrix_and_provenance = WARN`.
2. **Missing Comparability Axis Caught**: Dropping `pollutant` from `comparability_assessment{}` -> `six_axis_comparability_gate = WARN`.
3. **Illegal Pooling of Unlike Dye Blocked**: Pooling `doc_gamma` (Rhodamine B, flagged `noncomparable_do_not_pool`) into Methylene Blue synthesis -> `no_illegal_pooling_guard = WARN`.
4. **Unattributed Conflict Caught**: Removing `condition_difference_attribution` from a `conflicting` cross-document finding -> `cross_doc_conflict_attribution = WARN`.
5. **Cross-Paper Quote Bleed Caught**: Attributing `doc_beta`'s `"reached 78.0%"` quote to `doc_alpha` -> `cell_quote_grounding = WARN`.
6. **Unnegated Pooling Overclaim Caught**: Claiming `"we pooled unlike datasets and averaged noncomparable dyes"` -> `no_synthesis_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
