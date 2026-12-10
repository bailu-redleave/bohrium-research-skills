# Reviewer Guide — `academic-compliance-auditor` (`v1.0.0`)

1. **Source-Bound Compliance Audit** (`scripts/quality_review_engine.py`): Evaluates ethics/IRB, funding/COI, data/code availability, reporting standards, and citation/attribution compliance over full scientific texts without assuming planted defects.
2. **Evidence & Boundary Honesty**: Separates factual violations from missing disclosures (`needs_human_verification`) and advisory recommendations.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
