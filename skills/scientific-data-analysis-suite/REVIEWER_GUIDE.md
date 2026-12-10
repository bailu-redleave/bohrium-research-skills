# Reviewer Guide — `scientific-data-analysis-suite` (`v1.0.0`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-95620c56`.
2. **Scope Guardrail**: Original paper cases and legacy baselines are never relabeled as this new dataset version; never claim that Lin approved these new cases.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
