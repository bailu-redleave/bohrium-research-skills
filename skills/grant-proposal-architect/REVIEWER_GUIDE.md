# Reviewer & Independent Audit Guide — `grant-proposal-architect`

To audit any `/app/output/` grant proposal package produced by this skill:

1. **Run Standalone Verifier**:
   ```bash
   python3 /app/output/verify_grant_proposal.py --output-dir /app/output --input-dir /input
   ```
   Confirm `errors=0` (all 7 elements present, zero broken Objective-Content-Route-KPI rows, editable draft present, `/input/` SHA-256 unchanged).
2. **Inspect `grant-draft-sections.md` & `element-alignment-matrix.csv`**:
   - Confirm prose is directly insertable into a proposal (not generic advice) and free of unverified hype modifiers.
   - Verify every objective maps 1-to-1 to concrete content tasks, technical route steps, KPIs, and risk fallbacks.
3. **Audit `evidence-traceability.json`**:
   - Verify external literature papers remain attributed to `external_author_source` (never claimed as the applicant's own prior work).
   - Verify real applicant evidence absent from `/input/` is explicitly listed in `applicant_confirmations_required[]` rather than fabricated.
