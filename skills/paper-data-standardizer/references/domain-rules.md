# Domain Rules — Literature-Extracted Data Cleaning & Standardization

## 1. Rule-Numbered Provenance

- Every transformation (field rename, decimal/locale cleanup, unit conversion, deduplication, or escalation) must cite a defined `rule_id` (`R01..Rk`) with explicit priority, formula/action, and failure condition.
- Never overwrite original raw literature values or units; retain both raw and standardized columns in `cleaned-table.csv` and log changes in `row-change-log.csv`.

## 2. Context-Bound Deduplication vs Replicates

- `duplicate_extraction`: Two rows extracted from the SAME `source_paper_id` under the SAME `condition_context` representing the same reported entry.
- `replicate_kept_separate`: Different experimental conditions (e.g., 25 C vs 60 C), different sample batches, or different papers MUST NOT be merged.

## 3. Unknown Units, Missing Values & Scientific Conflicts

- Missing cells (`kept_missing_null`) and unknown/ambiguous units (`human_review_unknown_unit`) MUST keep `normalized_value = null` (never coerce to 0 or guess a scale factor).
- Literal unit conversion never adjudicates conflicting scientific measurements; escalate conflicts (`human_review_scientific_conflict`) to `human-review-queue.csv`.
