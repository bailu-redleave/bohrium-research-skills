# Research Software Plugin & Automation Suite (`research-plugin-automation-suite` v1.0.0)

End-to-end scientific software plugin and automation suite unifying organizer-local SQLite transactional migration, real Datasette HTTP pagination/filter/CSV/HTML verification, retained source-file SHA-256 attribution, identity/alias resolution, conflict quarantine, rollback restoration, and reproducible operation traces.

## Quickstart

See `SKILL.md` for the `init` -> `sync` / `fetch-datasette` -> `build --strict` workflow.
Run unit tests: `python3 -B -m unittest discover -s tests -v`
Run 6-probe ablation: `python3 -B benchmarks/run_ablation.py`
