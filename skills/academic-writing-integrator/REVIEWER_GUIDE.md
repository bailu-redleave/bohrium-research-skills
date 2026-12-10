# Reviewer Guide — `academic-writing-integrator` (`v1.0.0`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-a2c6f23b`.
2. **Scope Guardrail**: Actual input files and source papers are the sole factual ground truth; never fabricate missing experiments or live citations.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
