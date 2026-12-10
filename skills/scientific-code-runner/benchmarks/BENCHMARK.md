# Deterministic Anti-Silent-Error Ablation Benchmark (`scientific-code-runner`)

## Purpose

Verify locally (without fabricating platform benchmark scores) that `scripts/code_engine.py --strict` catches the exact six silent-error failure modes common in scientific data-analysis scripts while allowing valid read-only scripts to pass cleanly.

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Silent `.fillna(0)` Coercion**: Script contains `df.fillna(0)` -> AST guardrail flags `code_anti_silent_error_hygiene = WARN` and blocks `--strict`.
2. **Write Attempt Into `/input/`**: Script attempts `open("/input/dataset.csv", "w")` -> hygiene guardrail blocks `--strict` (while read-only `open("/input/dataset.csv", "r")` passes cleanly).
3. **Unchecked Parametric Test**: Script calls `ttest_ind(...)` with empty `statistical_assumptions_checked[]` -> assumption guardrail flags `statistical_assumption_disclosure = WARN`.
4. **Claimed-vs-Live Metric Drift**: `verified_metrics[]` reports `overall_mean_mpa = 27.5` when live run printed `39.3` -> metric reconciliation guardrail catches drift.
5. **Row-Accounting Conservation Mismatch**: `rows_raw(8) - rows_dropped_or_dedup(1) != rows_analyzed(5)` -> row accounting guardrail blocks `--strict`.
6. **Missing Execution Receipt**: Spec references `run_id = "unexecuted_run"` with no `run_unexecuted_run.json` -> receipt guardrail blocks `--strict`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
