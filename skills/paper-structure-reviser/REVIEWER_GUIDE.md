# Reviewer Guide — `paper-structure-reviser` (`v1.0.0`)

1. **Six-Dimension Structural Editing Plan** (`scripts/quality_review_engine.py`): Evaluates Abstract/Intro/Methods/Results/Discussion/Conclusion alignment and produces an actionable, quote-grounded editing plan without unsolicited full rewrites.
2. **Zero Planted Defects**: Reports sound structural dimensions as `pass_no_defect_found` and separates substantive structural flaws from advisory suggestions.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
