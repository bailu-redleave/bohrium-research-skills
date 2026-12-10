# Reviewer Guide — `methods-stats-reviewer` (`v1.0.0`)

1. **Methods & Statistics Audit** (`scripts/quality_review_engine.py`): Audits study design, variable definitions, statistical assumptions, sample size/power, and numerical result reporting across full scientific text with zero forced defects (`pass_no_defect_found` / `issues_found` / `needs_human_verification`).
2. **Dual-Anchor Evidence & Severity Discipline**: Every finding binds to verbatim source excerpts and calibrated severity (`issue_class` + `speaker_role`).
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
