# Reviewer & Second-Rater Adjudication Guide — `study-quality-assessor`

This guide enables an independent reviewer or automated verifier to reproduce every study quality judgment in `/app/output/`:

1. **Run Standalone Verifier**:
   ```bash
   python3 /app/output/verify_study_quality.py --output-dir /app/output --input-dir /input
   ```
   Confirm `errors=0` (4-dimension coverage per study, valid 4-level bias labels, deterministic threshold grade closure, non-empty verbatim quotes on all non-abstained items, and unmodified `/input/` SHA-256 digests).
2. **Audit `quality-appraisal-table.csv`**:
   - Spot-check any `study_id` + `locator` + `verbatim_quote` directly against `/input/<source_rel>`.
   - Verify that every study with `availability_status=abstract_or_metadata_only` or `unreadable_or_missing` abstains honestly (`bias_level=insufficient_evidence`, `abstention_flag=true`) on full-text-only checkpoints rather than guessing `no_indication`.
3. **Audit `bias-grading-summary.json`**:
   - Verify `reported_overall_grade == computed_overall_grade` and inspect `threshold_rule_reason` and `grade_rationale`.
   - Review `human_review_hooks[]` for unresolved borderline items (`possibly_present` / `insufficient_evidence`), apply dual-reviewer adjudication, and record any systematic ambiguity as a `rubric_feedback_action` for the next checklist version.
4. **Verify Source-Bound Scope**:
   - Confirm `scope_boundary` and `search_and_corpus_scope` make zero ungrounded claims of live remote API coverage, global novelty, or peer-review/clinical decision replacement.
