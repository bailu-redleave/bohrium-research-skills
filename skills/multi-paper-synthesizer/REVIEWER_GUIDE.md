# Reviewer Guide — `multi-paper-synthesizer` (`v1.0.0`)

## Core Audit Mechanisms

1. **`comparison-workorder.json` + Multi-Document Cell Provenance** (`scripts/synth_engine.py`):
   - Rejects single-paper summaries (`< 2` distinct `source_document_id`s), binds every cell to `source_document_id` + `paragraph_id`, and grounds every cell quote against its own source document via `snap_quote_5level` to prevent cross-paper misattribution.
2. **Six-Axis Comparability Gate & Anti-Illegal-Pooling Guard**:
   - Enforces explicit verdicts on `task`, `metric`, `units`, `material`, `pollutant`, and `budget`, and blocks `quantitative_syntheses[]` from pooling any document marked `noncomparable_do_not_pool`.
3. **Conflict Attribution & Independent Replay CLI** (`/app/output/verify_comparison.py`):
   - Requires concrete `condition_difference_attribution` for every `conflicting` finding and verifies matrix coverage, 6-axis gate, and SHA-256 input immutability via `verify_comparison.py`.
