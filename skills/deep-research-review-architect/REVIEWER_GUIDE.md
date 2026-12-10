# Reviewer Guide — `deep-research-review-architect` (`v1.0.0`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-27d794ce`.
2. **Scope Guardrail**: Bounded finite-corpus synthesis only: never claim global completeness/novelty or completed unperformed experiments.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
