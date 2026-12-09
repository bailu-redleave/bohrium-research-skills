# Reviewer Guide — `numerical-method-verifier` v1.0.0

## Package Layout

- `SKILL.md`: Compact 3-command Agent workflow (`init` → `run` → `build`) + 6 numerical verification redlines.
- `SUBMISSION.md`: Structured submission summary (`好任务 / 好作品 / 好效果`).
- `scripts/repro_engine.py`: Zero-dependency Python 3.9+ environment snapshotter, AST script inspector, isolated subprocess runner with repeat determinism tracking, and 10-check tolerance & discrepancy auditor.
- `scripts/core_guardrails.py`: Shared strict JSON parser, 5-level quote grounder, early partial checkpoint manager, and strict JSON Schema contract validator.
- `references/domain-rules.md`: Graded reproducibility verdict rules, parameter provenance taxonomy, and 7-category discrepancy attribution rubric.
- `assets/repro-spec-template.json`: Annotated template matching the synthetic minimal demo.
- `examples/minimal-demo/`: Self-contained synthetic dual-solver ODE example (RK4 vs Euler; clearly synthetic).
- `benchmarks/run_ablation.py` & `tests/test_workflow.py`: 6 adversarial guardrail probes + full end-to-end execution tests.

## Quick Verification Commands

```bash
python3 scripts/repro_engine.py --help
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
