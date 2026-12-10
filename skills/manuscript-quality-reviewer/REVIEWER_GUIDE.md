# Reviewer Guide — `manuscript-quality-reviewer` (`v1.0.0`)

## Core Audit Mechanisms

1. **Six Honest Review Facets + Three Structural Alignment Checks** (`scripts/quality_review_engine.py`):
   - Audits all 6 mandatory facets (`pass_no_defect_found` / `issues_found` / `needs_human_verification` / `not_applicable_in_input`) plus `abstract_vs_body`, `intro_questions_vs_conclusions`, and `methods_vs_results`.
2. **False-Positive Control (`issue_class` + `speaker_role`) & Dual-Anchor Quote Grounding**:
   - Distinguishes `substantive_method_flaw` from `reporting_completeness_gap` and `publishability_normative`, separates `manuscript_author` from `cited_prior_work`, and grounds both `verbatim_quote` and `counter_quote` via `snap_quote_5level`.
3. **Independent Replay Script** (`/app/output/verify_quality_review.py`):
   - Independently re-verifies 6-facet completeness, findings ledger, and input SHA-256 immutability.
