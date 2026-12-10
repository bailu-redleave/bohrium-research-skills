# Reviewer Guide — `paper-data-standardizer` (`v1.0.0`)

## Core Audit Mechanisms

1. **Numbered Rule Registry & 100% Row Provenance** (`scripts/paper_clean_engine.py`):
   - Checks every input row appears in `cleaned-table.csv` retaining `raw_value`/`raw_unit` alongside `normalized_value`/`target_unit` and referencing only defined `rule_id` entries.
2. **Unit-Conversion Arithmetic & Null Honesty**:
   - Independently checks `raw_value * conversion_factor + conversion_offset == normalized_value` and rejects non-null fabricated values on `kept_missing_null` or `human_review_unknown_unit` rows.
3. **Context-Bound Dedup & Human-Review Escalation**:
   - Blocks merging rows with differing `source_paper_id` or `condition_context`, requires every `human_review_*` row to enter `human-review-queue.csv`, and ships standalone `/app/output/verify_paper_cleaning.py`.
