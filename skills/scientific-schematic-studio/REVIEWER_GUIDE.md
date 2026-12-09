# Reviewer Guide — `scientific-schematic-studio`

1. **Read `SKILL.md`** for the 2-command workflow (`init` -> `build` -> visual PNG check) and six fidelity guardrails.
2. **Inspect core engine**: `scripts/schematic_engine.py` (stdlib SVG generator + source-preserving editor; optional PDF/PNG export cascade) and `scripts/core_guardrails.py`.
3. **Run automated checks**:
   - `python3 -B -m unittest discover -s tests -v` (compartment pathway schematic, source-preserving SVG edit, Matplotlib chart, polarity flip adversarial check, `--help` smoke, zero `__pycache__`).
   - `python3 -B benchmarks/run_ablation.py` (6-probe synthetic offline benchmark).
4. **Minimal demo**: see `examples/minimal-demo/`.
