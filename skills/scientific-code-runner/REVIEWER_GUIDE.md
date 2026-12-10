# Reviewer Guide — `scientific-code-runner` (`v1.0.0`)

## What to Inspect

1. **Zero-Dependency Core & Read-Only Input Protection** (`scripts/code_engine.py`):
   - `init` opens SQLite databases via URI `?mode=ro` + `PRAGMA query_only = ON;` and records SHA-256 hashes of every file under `--input`.
   - `build` re-hashes every input file and fails `--strict` if any byte under `/input/` was altered.
2. **Repeat-Run Determinism & Live Metric Grounding** (`cmd_run`, `cmd_build`):
   - `run` executes the generated script in an isolated subprocess with pinned `PYTHONHASHSEED` and `ANALYSIS_SEED`, checking `max_repeat_delta <= 1e-10` across repeats.
   - `build` verifies every `verified_metrics[]` entry against actual live stdout metrics (supporting both `key=value` and JSON stdout lines).
3. **AST Anti-Silent-Error Hygiene** (`_audit_code_ast_and_hygiene`):
   - Parses generated code with Python `ast` to detect `.fillna(0)` without false-triggering on comments, distinguishes read-only `open('/input/...')` from write-mode writes into `/input/`, flags hardcoded personal user paths, and enforces `statistical_assumptions_checked[]` whenever parametric tests (`t-test`, `ANOVA`, `Pearson r`, `OLS`) appear.
4. **Independent Reproduction** (`reproduce_analysis.py`):
   - Generated automatically inside `/app/output/`; run `python3 reproduce_analysis.py --output-dir <out> --input-dir <in> --rerun` to verify SHA-256 input immutability and replay the archived script with the recorded seed and CLI arguments.

## Local Self-Check Commands

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
