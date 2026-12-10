# Cross-Site Research Workflow Orchestrator (`cross-site-research-orchestrator` v1.0.0)

Deterministic cross-site scientific workflow orchestration combining real local Datasette HTTP pagination/filter/CSV/HTML traversal, transactional SQLite state synchronization, canonical field/unit alignment, permission boundary declarations, checkpoint recovery, and full before/after operation traces.

## Quickstart

See `SKILL.md` for the `init` -> `sync` / `fetch-datasette` -> `build --strict` workflow.
Run unit tests: `python3 -B -m unittest discover -s tests -v`
Run 6-probe ablation: `python3 -B benchmarks/run_ablation.py`
