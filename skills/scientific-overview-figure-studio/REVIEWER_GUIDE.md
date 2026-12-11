# Reviewer Guide — `scientific-overview-figure-studio` (`v1.0.1`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-38e0cc33`.
2. **Scope Guardrail**: Ground `figure03` in primary biological sources and charts in actual source data; real editable SVG/PNG/PDF and source-preserving SVG edits required.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
