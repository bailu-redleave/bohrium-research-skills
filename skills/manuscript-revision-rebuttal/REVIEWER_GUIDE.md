# Reviewer Guide — `manuscript-revision-rebuttal`

1. **Read `SKILL.md`** for the 2-command workflow (`init` -> `build`) and six controlled-revision guardrails.
2. **Inspect core engine**: `scripts/revision_engine.py` (stdlib only, `sys.dont_write_bytecode = True`) and `scripts/core_guardrails.py`.
3. **Run automated checks**:
   - `python3 -B -m unittest discover -s tests -v` (end-to-end multi-reviewer revision with sub-item splitting, adversarial phantom-edit/overclaim/unit-swap/tone detection, `--help` smoke, zero `__pycache__`).
   - `python3 -B benchmarks/run_ablation.py` (6-probe synthetic offline benchmark).
4. **Minimal demo**: see `examples/minimal-demo/`.
