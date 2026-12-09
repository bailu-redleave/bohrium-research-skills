# Local Synthetic Ablation Benchmark — `research-archive-governor` v1.0.0

> Notice: All 6 probes in `benchmarks/run_ablation.py` execute on the synthetic 5-file batch in `examples/minimal-demo/`. They verify guardrail sensitivity and do not represent official platform hidden cases or scores.

| Probe | Injected Failure Mode | Expected Guardrail Trigger |
|---|---|---|
| P1 | Silently dropped input file (`archive_plan` missing 1 file) | `all_files_accounted_100pct = WARN` |
| P2 | Exact SHA-256 duplicate (`backup_copy_protocol.md`) archived as second canonical file | `content_hash_dedup_audit = WARN` |
| P3 | Target archive filename collision (two files mapped to same archive path) | `sha256_ingest_parity_no_collision = WARN` |
| P4 | Version `supersedes` declared without `version_diff_summary` | `version_lineage_integrity = WARN` |
| P5 | Unreadable 0-byte file omitted from `exceptions[]` | `unreadable_quarantine_honesty = WARN` |
| P6 | False completion overclaim (`"all files archived with zero issues"`) | `no_false_completion_overclaim = WARN` |
