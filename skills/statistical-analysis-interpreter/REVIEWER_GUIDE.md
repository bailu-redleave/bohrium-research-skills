# Reviewer Guide — `statistical-analysis-interpreter`

1. **Architecture**: Read `SKILL.md` (66 lines) and `scripts/stats_engine.py`. The Skill computes real statistics directly from `/input/` CSV/TSV/SQLite data using stdlib exact beta/gamma incomplete functions (or `scipy.stats` when available).
2. **Guardrails**: Run `python3 benchmarks/run_ablation.py` to inspect 6 deterministic failure probes (mismatched `reported_n`, causal overclaim on observational data, provenance/Lin-approval overclaim, unsafe SQLite write attempt, missing `cleaning_rules`, and unbound interpretation claim).
3. **Tests**: Run `python3 tests/test_workflow.py` for end-to-end CSV + temporary SQLite verification.
