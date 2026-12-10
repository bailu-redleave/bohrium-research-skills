# Reviewer Guide — `iterative-lit-search-agent` (`v1.0.0`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `agent-7d0e6569`.
2. **Scope Guardrail**: Respect finite local snapshots and incremental import cutoffs; never claim live remote coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
