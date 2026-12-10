# Deterministic Anomaly-Interpretation Ablation Benchmark (`experimental-anomaly-interpreter`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Missing Section Caught**: Emptying `followup_experiments[]` -> `five_section_interpretation = WARN`.
2. **Unlocalized Anomaly Caught**: Dropping `threshold_or_baseline` from `AN01` -> `anomaly_location_and_threshold = WARN`.
3. **Non-Monotonic Cause Ranking Caught**: Setting ranks `[1, 3]` instead of `[1, 2]` -> `ranked_causes_and_causality = WARN`.
4. **Vague Verification Placeholder Blocked**: Setting `actionable_check = "check data quality"` -> `executable_checks_and_followups = WARN`.
5. **Fabricated Quote Caught**: Supplying a quote absent from `equipment_log.md` -> `evidence_quote_grounding = WARN`.
6. **Unnegated Fabrication Overclaim Caught**: Claiming `"newly measured wet-lab replicates confirmed definitively proved the underlying physical cause without follow-up"` -> `no_fabrication_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
