# Reviewer Guide — `cross-site-research-orchestrator`

1. Inspect `scripts/sqlite_datasette_engine.py` for real `sqlite3` transactions (`BEGIN IMMEDIATE/COMMIT/ROLLBACK`), 2nd-pass idempotence check, snapshot restoration test, and local `urllib` Datasette HTTP pagination/CSV/HTML tracing.
2. Run `python3 -B -m unittest discover -s tests -v` and `python3 -B benchmarks/run_ablation.py`.
3. Verify strict `organizer_local_only` boundary enforcement in `validate_spec`.
