# Reviewer Guide — `research-archive-governor` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> governance plan -> `build`) |
| `scripts/archive_engine.py` | Pure stdlib engine: 6-dim audit, SHA-256 duplicate & version family scan, real `/app/output/archive/` materialization with byte-identical checksum parity, 8 guardrails, `verify_archive.py` + `rollback_archive.py` generators |
| `scripts/core_guardrails.py` | Shared strict JSON I/O, SHA-256 helpers, non-overwriting early checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | 6-dimension governance rules, action enum, metadata provenance rules, version-chain & quarantine policies |
| `assets/archive-spec-template.json` | Reusable `archive-spec.json` template |
| `examples/minimal-demo/` | Synthetic 5-file batch featuring v1/v2 version lineage, renamed exact SHA-256 duplicate, admin version note, and 0-byte empty file for quarantine |
| `tests/test_workflow.py` | Strict E2E test verifying materialized SHA-256 parity, `verify_archive.py`, `rollback_archive.py`, and corrupt-PDF quarantine |
| `benchmarks/run_ablation.py` | 6 adversarial probes verifying every guardrail |
