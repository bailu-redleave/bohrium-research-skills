---
name: paper-data-standardizer
description: Rule-numbered cleaning and standardization of quantitative records extracted from scientific papers — preserving raw values/units alongside verified linear unit conversions, keeping missing/unknown-unit fields null rather than fabricated, enforcing context-bound deduplication (never merging differing conditions or studies), escalating scientific conflicts to a human-review queue, and maintaining full row-to-paper provenance. Use when standardizing heterogeneous extracted literature tables.
---

# Paper Data Standardizer (`v1.0.0`)

Standardize heterogeneous literature-extracted tables with numbered rules, verified unit-conversion math, context-bound deduplication, honest null preservation for missing/unknown units, and row-level traceability back to original papers.

## Fast 2-Step Workflow

### Step 1: Inventory Extracted Tables & Source Papers (`init`)

```bash
python3 /skills/weekly-skill/scripts/paper_clean_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/raw-rows-inventory.csv`. Inspect every extracted row identity, column alias, unit format/locale variant, missing or unknown-unit record, duplicate extraction vs distinct experimental condition, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Numbered Cleaning Spec & Build Verified Bundle (`build`)

Update `/app/work/clean-spec.starter.json` -> `/app/work/clean-spec.json`:
- **`cleaning_rules[]`**: Define priority-ordered numbered rules (`R01`, `R02`, ...) with `category`, `formula_or_action`, and `failure_condition`.
- **`field_mappings[]`**: Document column/synonym normalization and any unmapped columns.
- **`cleaned_records[]`**: Account for 100% of rows in `raw-rows-inventory.csv`, preserving `row_id`, `source_paper_id`, `condition_context`, `raw_value`, `raw_unit`, `normalized_value`, `target_unit`, `conversion_factor` (when numerically converting units), `row_status` (`standardized`, `kept_missing_null`, `duplicate_extraction_merged`, `human_review_unknown_unit`, `human_review_scientific_conflict`, or `human_review_out_of_range`), and `rule_ids_applied[]`.
- **`merge_decisions[]`**: Only apply `duplicate_extraction` to identical paper + identical condition contexts; keep distinct experiments/conditions separate (`replicate_kept_separate`).
- **`human_review_queue[]`**: Escalate every `human_review_*` row (unknown units, out-of-range anomalies, or conflicting scientific values under the same condition).
- **`evidence_quotes[]`** & **`contract_fields`**: Ground key verbatim source excerpts and fill any custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/paper_clean_engine.py build \
  --spec /app/work/clean-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Standardization Rules

1. **Preserve Raw Values & Units**: Never overwrite original literature numbers or units; record conversion formulas and check arithmetic deterministically.
2. **Keep Missing & Unknown Units Null**: Never fabricate or coerce missing values or unknown units into numbers — keep `normalized_value = null` and queue unknown units for human review.
3. **Context-Bound Deduplication**: Never merge rows from different `source_paper_id` or different `condition_context`; separate duplicate extractions from replicate experiments.
4. **Conversion != Conflict Resolution**: Literal unit conversion exposes scientific disagreements but never resolves them; escalate conflicts transparently and distinguish organizer format fixtures from original author raw lab data.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with numbered rules, field mappings, cleaned records, merge decisions, human-review queue, and scorecard)
- `cleaning-report.md`, `cleaned-table.csv`, `row-change-log.csv`, `human-review-queue.csv`, `unit-conversion-rules.json`, `operations-log.json`, `validation.json`
- Standalone `verify_paper_cleaning.py` (verifies rule registry, 100% row provenance, and input SHA-256 immutability)

In your final reply, concisely summarize the numbered rules applied, row counts by status, unit conversions verified, duplicate merges vs kept replicates, escalated human-review conflicts/unknown units, and `/app/output/` deliverables.
