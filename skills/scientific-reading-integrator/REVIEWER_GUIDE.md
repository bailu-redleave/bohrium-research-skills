# Reviewer Guide — `scientific-reading-integrator` (`v1.0.0`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-a028c71c`.
2. **Scope Guardrail**: Answer strictly from supplied `/input/` files without fabricating unreported parameters or external citations.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
