# Deterministic Paper-Data-Cleaning Ablation Benchmark (`paper-data-standardizer`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Undefined Rule ID Caught**: Referencing `R99` not in `cleaning_rules[]` -> `row_provenance_and_100pct_coverage = WARN`.
2. **Fabricated Value on Unknown Unit Caught**: Writing `normalized_value = 4.2` for `human_review_unknown_unit` row `ROW05` -> `unit_conversion_and_null_honesty = WARN`.
3. **Unit Conversion Arithmetic Error Caught**: Converting `0.00125 S/cm * 1000` into `12.5` instead of `1.25` -> `unit_conversion_and_null_honesty = WARN`.
4. **Cross-Condition Illegal Merge Caught**: Merging `ROW01` (`25C_dry_Ar`) and `ROW03` (`60C_dry_Ar`) as `duplicate_extraction` -> `context_bound_dedup_safety = WARN`.
5. **Unqueued Human-Review Item Caught**: Omitting `ROW05` (`human_review_unknown_unit`) from `human_review_queue[]` -> `human_review_conflict_queue = WARN`.
6. **Unnegated Conflict-Resolution Overclaim Caught**: Claiming `"unit conversion resolved the scientific conflict"` -> `no_cleaning_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
