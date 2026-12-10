# Reviewer Guide — `writing-boundary-task-router` (`v1.0.0`)

1. **Per-Turn Mode & Scope Reset** (`scripts/boundary_guard.py`): Classifies active turn mode, isolates authorized paragraph IDs, and prevents prior-turn editing rule bleed.
2. **Natural Contract Verification**: Blocks unrequested wrapper headers, verbatim modifications, out-of-scope edits, and silent guessing on ambiguous turns.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
