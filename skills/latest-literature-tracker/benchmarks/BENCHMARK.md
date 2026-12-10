# Deterministic Incremental-Tracking Ablation Benchmark (`latest-literature-tracker`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Inverted UTC Window Rejected**: `window_start_utc > window_end_utc` -> `utc_window_valid = WARN` and blocks `--strict`.
2. **Unclassified Snapshot Record Caught**: Omitting `C04` from `incremental_records[]` -> `all_record_diff_100pct = WARN`.
3. **Version-Chain Duplicate Alert Blocked**: Dispatching alerts for both `P01` (prior preprint) and `C01` (published journal version in the same `VC_01` chain) -> `version_chain_dedup_integrity = WARN`.
4. **Suppressed Record Alert Leakage Caught**: Putting `C02` (`already_seen_suppressed`) into `alerts_dispatched[]` -> `alert_suppression_and_retraction_hygiene = WARN`.
5. **Missed Retraction Escalation Caught**: Classifying `retraction_notice` as `erratum_or_retraction` while omitting it from `alerts_dispatched[]` -> `alert_suppression_and_retraction_hygiene = WARN`.
6. **Unnegated Live-Remote / Global-Novelty Overclaim Caught**: Claiming `"live remote coverage with global latest-publication guaranteed"` -> `no_scope_overclaim_guard = WARN` (whereas honest negated disclaimers pass).

Run:

```bash
python3 benchmarks/run_ablation.py
```
