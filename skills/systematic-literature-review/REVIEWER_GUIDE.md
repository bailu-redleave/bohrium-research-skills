# Reviewer Guide — `systematic-literature-review`

1. **Read `SKILL.md`** (compact playbook) for the exact 2-command workflow (`init` -> `build`) and six fidelity guardrails.
2. **Inspect core engine**: `scripts/review_engine.py` (stdlib only, `sys.dont_write_bytecode = True`, no `eval()`) and `scripts/core_guardrails.py`.
3. **Run automated checks**:
   - `python3 -B -m unittest discover -s tests -v` (end-to-end 10-record screening, prospective protocol fallback, adversarial drift/PRISMA/query checks, strict contract schema).
   - `python3 -B benchmarks/run_ablation.py` (6-case synthetic ablation benchmark; labeled synthetic, not formal test outputs).
4. **Minimal demo**: see `examples/minimal-demo/` for illustrative input, command, and expected artifact layout.
