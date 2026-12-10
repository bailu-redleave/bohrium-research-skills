# Reviewer Guide — `latest-literature-tracker` (`v1.0.0`)

## Core Audit Points

1. **Canonical Multi-Source Deduplication & Version Chains** (`_canonical_key`, `_build_version_chains`):
   - Parses Crossref (`message.items`), EuropePMC (`resultList.result`), CSV/TSV, JSONL, and Markdown/PDF inputs; strips arXiv version suffixes (`v1`/`v2`) and matches identical normalized titles to link preprints, journal versions, duplicates, and errata/retractions into `version-chains.json`.
2. **UTC Time Windows, Watermark Diff & Delayed-Index Catch-Up**:
   - Enforces valid ISO-8601 UTC windows (`window_start_utc <= window_end_utc`) and distinct `prior_watermark_id -> current_watermark_id`, separating `new_discovery`, `delayed_index_catchup`, `version_update`, `erratum_or_retraction`, and suppressed classes across 100% of records in `incremental-diff.csv`.
3. **Alert Hygiene & Idempotency Replay** (`_compute_idempotency_key`, `verify_increment.py`):
   - Blocks suppressed records from leaking into `alerts_dispatched[]`, blocks duplicate alerts within the same version chain, enforces escalation of every `erratum_or_retraction`, and generates a deterministic SHA-256 `idempotency_key` verified independently by `/app/output/verify_increment.py`.
