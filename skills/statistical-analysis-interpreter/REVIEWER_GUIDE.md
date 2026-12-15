# Reviewer Guide — `statistical-analysis-interpreter` v3.1.0

1. **Architecture**: Read [SKILL.md](SKILL.md) (43 lines) and [scripts/stats_engine.py](scripts/stats_engine.py). The Skill computes real statistics directly from `/input/` CSV/TSV/SQLite data using pure-stdlib exact beta/gamma/DP/permutation engines (with optional `scipy.stats` upgrade when installed), plus Koenker Breusch-Pagan heteroscedasticity, residual Shapiro-Wilk/JB normality, Bootstrap 95% CIs, IQR outlier sensitivity, CSV-vs-SQLite parity, statistical-vs-practical significance alignment, and editable SVG diagnostic plots.
2. **Guardrails (Ablation)**: Run `python3 -B benchmarks/run_ablation.py` to inspect 6 deterministic failure probes (`reported_n` mismatch, causal overclaim on observational data, provenance overclaim, unsafe SQLite write attempt, missing `cleaning_rules`, and unbound interpretation claim).
3. **Full Test Suite & SciPy Precision Cross-Check**:
   - `python3 -B -m unittest discover -s tests -v` (25+ tests across `test_workflow.py`, `test_stress.py`, `test_v21_stats.py`, `test_v3_stats.py`, `test_v31_diagnostics.py`).
   - `python3 -B benchmarks/scipy_check.py /tmp/sb` (132 checks, max error ~`2.2e-16`) and `python3 -B benchmarks/crosscheck_extended.py /tmp/sb` (216 checks, max error ~`1.6e-14`).
