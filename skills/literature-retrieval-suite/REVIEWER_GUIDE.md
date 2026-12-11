# Reviewer Guide — `literature-retrieval-suite` (`v1.0.1`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-baddb1f9`.
2. **Scope Guardrail**: Finite snapshot only: never claim live remote databases, global recall, or fabricated human review; treat synthetic duplicate/conflict exports in search09 strictly as input fixtures.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
