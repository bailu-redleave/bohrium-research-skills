# Reviewer Guide — `manuscript-evidence-auditor` (`v1.0.0`)

1. **Core Workflow**: See `SKILL.md` for the deterministic 2-step `init -> build --strict` workflow targeting `challenge-398dc732`.
2. **Scope Guardrail**: Full scientific text is the ground truth; never invent forced or planted defect verdicts on clean sections.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
