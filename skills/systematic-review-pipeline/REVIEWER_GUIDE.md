# Reviewer Guide — `systematic-review-pipeline` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> 5-stage PRISMA modeling -> `build`) |
| `scripts/prisma_engine.py` | Pure stdlib engine: candidate inventory, duplicate detection, 9 PRISMA guardrails, CSV/JSON/Markdown exports, `verify_prisma.py` generator |
| `scripts/core_guardrails.py` | Shared 5-level quote snapper, early non-overwriting checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | PRISMA two-stage flow equations, Boolean query rules, 4-dimension quality appraisal rubric |
| `assets/prisma-spec-template.json` | Reusable `prisma-spec.json` template |
| `examples/minimal-demo/` | Synthetic 5-record systematic review corpus covering duplicate removal, Stage-1 exclusion, Stage-2 no-fulltext exclusion, and 2 included appraised studies with contrasting outcomes |
| `tests/test_workflow.py` | Strict E2E test + live `verify_prisma.py` CLI + corrupt PDF quarantine |
| `benchmarks/run_ablation.py` | 6 adversarial probes verifying every PRISMA guardrail |
