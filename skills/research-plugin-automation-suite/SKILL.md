---
name: research-plugin-automation-suite
description: "End-to-end scientific software plugin and automation suite unifying organizer-local SQLite transactional migration, real Datasette HTTP pagination/filter/CSV/HTML verification, retained source-file SHA-256 attribution, identity/alias resolution, conflict quarantine, rollback restoration, and reproducible operation traces."
---

# Research Software Plugin & Automation Suite (`v2.0.0`)

Execute reproducible, auditable scientific data collection, cross-site Datasette HTTP traversal, and transactional SQLite migration — preserving 100% retained source-file SHA-256 attribution, canonical identity/alias deduplication, conflict quarantine, idempotence, and verified rollback restoration strictly within organizer-local boundaries.

## Fast 2-Step (+ Real Sync) Workflow

### Step 1: Inventory Sources, Snapshot SQLite & Probe Local Services (`init`)

```bash
python3 /skills/weekly-skill/scripts/sqlite_datasette_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` and `/app/work/material-index.json`. Confirm all published source files, initial SQLite schemas/row counts, pre-migration snapshot SHA-256, and organizer-local Datasette HTTP endpoints (NEVER treat organizer-local snapshots as live external services or Bohrium Scientific Space).

### Step 1b (When Executing Real SQLite / Datasette Operations)

Run real transactional SQLite sync (atomic `BEGIN IMMEDIATE/COMMIT`, 2nd-pass idempotence delta=0, and snapshot rollback test) and real local Datasette pagination/filter/CSV/HTML fetch:

```bash
python3 /skills/weekly-skill/scripts/sqlite_datasette_engine.py sync \
  --db /app/work/target.sqlite --table <TABLE> --key-col <KEY_COL> \
  --records /app/work/mapped-records.json --out-report /app/work/sync-report.json

python3 /skills/weekly-skill/scripts/sqlite_datasette_engine.py fetch-datasette \
  --url http://127.0.0.1:<PORT>/<DB> --out-dir /app/work --max-pages 5
```

### Step 2: Enforce 10 Deterministic Guardrails & Emit Deliverables (`build`)

Edit `/app/work/workflow-spec.starter.json` -> `/app/work/workflow-spec.json` with exact source attributions, field mappings, dedup/alias/conflict decisions, SQLite pre/post SHA-256 & row counts, Datasette HTTP traces, before/after operation steps, and any boundary/404/recovery events. Then run:

```bash
python3 /skills/weekly-skill/scripts/sqlite_datasette_engine.py build \
  --spec /app/work/workflow-spec.json \
  --case /input/case.json \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output
```

Default non-blocking build (`rc=0`); inspect `/app/output/validation.json`, fix any flagged issue, and rebuild until `PASS`.

## Five Hard Operational Red Lines

1. **Organizer-Local Boundary Honesty**: Explicitly declare `service_boundary.scope = "organizer_local_only"` (`live_external_accessed: false`, `bohrium_cloud_accessed: false`); never claim external cloud sync or bypass auth/CAPTCHA/404.
2. **100% Source File Retention & Attribution**: Retain every original source file with verbatim SHA-256 and exact bibliographic/source attribution.
3. **Real Transactional SQLite + Idempotence + Rollback**: Never simulate DB success; commit atomically, verify 2nd-run delta `== 0`, and verify snapshot restoration.
4. **Canonical Identity, Alias & Conflict Quarantine**: Separate `new_insert`, `exact_duplicate`, `alias_merged`, `suspected_duplicate_review`, and `conflict_quarantined` without silent overwrites.
5. **Verifiable Datasette HTTP & Operation Trace**: Record real HTTP status codes (including 404/refusals), pagination, filters, CSV/HTML SHA-256, and step-by-step before/after states.

## `/app/output/` Deliverables

- `result.json`, `migration-report.md`, `field-mapping.csv`, `operation-trace.json`, `integrity-diff.json`, `validation.json`, `verify_workflow.py`
