# Reviewer Guide — `scientific-sql-analyst` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> SQL/dictionary design -> `build`) |
| `scripts/sql_engine.py` | Pure stdlib `sqlite3` engine: read-only URI introspection (`mode=ro`, `PRAGMA query_only=ON`), CSV read-only mirror fallback, live SQL execution, join-inflation & coded-field guards, `reproduce_queries.py` generator |
| `scripts/core_guardrails.py` | Shared strict JSON I/O, SHA-256 verification, non-overwriting early checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | Read-only safety rules, 1-to-many CTE pre-aggregation guidance, coded-field rules, NULL handling |
| `assets/sql-spec-template.json` | Reusable `sql-spec.json` template |
| `examples/minimal-demo/` | Synthetic 2-table demo (`samples.csv`, `measurements.csv`, `data-dictionary.md`) with 1-to-many relationship, NULL values, and coded `status_code` |
| `tests/test_workflow.py` | Strict E2E tests on BOTH CSV mirror AND real temporary `.sqlite` database + live `reproduce_queries.py` CLI |
| `benchmarks/run_ablation.py` | 6 adversarial probes verifying every guardrail |
