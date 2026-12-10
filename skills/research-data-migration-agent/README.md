# Research Data Collection & Migration Agent (`research-data-migration-agent` v1.0.0)

Transactional multi-source scientific data collection, canonical field mapping, exact/alias/conflict deduplication, idempotent SQLite migration with pre-migration snapshot rollback, full retained source-file SHA-256 attribution, and post-migration integrity auditing across organizer-local targets.

## Quickstart

See `SKILL.md` for the `init` -> `sync` / `fetch-datasette` -> `build --strict` workflow.
Run unit tests: `python3 -B -m unittest discover -s tests -v`
Run 6-probe ablation: `python3 -B benchmarks/run_ablation.py`
