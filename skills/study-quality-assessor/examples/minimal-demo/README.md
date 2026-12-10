# Minimal Demo — `study-quality-assessor`

This self-contained 2-study demo mirrors mixed local full-text and organizer-local Crossref/EuropePMC snapshot inputs:
- `paper_01_fulltext.md`: Full-text prospective ICU cohort study where all 4 dimensions are grounded to exact section quotes; 1 `explicitly_present` attrition defect (27.9pct complete-case exclusion without sensitivity analysis) + 1 `possibly_present` unblinded outcome adjudication deterministically yield `overall_grade = "low"`.
- `paper_02_crossref_snapshot.json`: Local metadata + abstract-only snapshot with retained local reference graph; full methods/bias/reporting sections are absent locally, so full-text checkpoints abstain honestly as `insufficient_evidence`, yielding `overall_grade = "abstained_insufficient_evidence"`.

Run `tests/test_workflow.py` to verify the full `init -> build --strict -> verify_study_quality.py` pipeline.
