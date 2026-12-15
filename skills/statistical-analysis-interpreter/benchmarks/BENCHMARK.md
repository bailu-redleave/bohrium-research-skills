# Guardrail Ablation Benchmark — `statistical-analysis-interpreter` v3.1.0

`run_ablation.py` evaluates 6 deterministic statistical-integrity probes against `scripts/stats_engine.py`:

| Probe | Failure Mode | Expected Result |
|---|---|---|
| P1 | Mismatched `reported_n` vs actual CSV row count | Blocked (`FAIL`) |
| P2 | Causal overclaim ("directly causes") on `observational_dataset` | Blocked (`FAIL`) |
| P3 | Dataset provenance overclaim ("Lin approved these new cases") | Blocked (`FAIL`) |
| P4 | Unsafe non-read-only SQLite mutation (`DROP TABLE`) | Blocked (`FAIL`) |
| P5 | Missing `cleaning_rules[]` audit policy | Blocked (`FAIL`) |
| P6 | Interpretation claim bound to nonexistent `analysis_id` | Blocked (`FAIL`) |

Run locally: `python3 benchmarks/run_ablation.py`.
