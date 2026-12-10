# Reviewer Guide — `academic-bilingual-translator`

1. **Dual Editable Outputs**: Emits clean `translated-manuscript.md` and unit-aligned `bilingual-aligned.md` plus `terminology-table.csv` and `fidelity-audit.json`.
2. **Deterministic Fidelity Guardrails**: Enforces significant-digit equality (`1.50 != 1.5`), comparison operator multisets, `sci_tokens` (`PM2.5`, `CO2`), compound-unit denominators (`mg/kg`), canonical cross-ref IDs (`Fig. 2a` <-> `图 2a`), and hedge-strength bounds.
3. **Standalone Re-verification**: Generates `/app/output/verify_translation.py` and passes `unittest` + 6 deterministic ablation probes (`benchmarks/run_ablation.py`).
