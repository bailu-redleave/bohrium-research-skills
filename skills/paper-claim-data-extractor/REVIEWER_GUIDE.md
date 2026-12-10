# Reviewer Guide — `paper-claim-data-extractor` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> field extraction -> `build`) |
| `scripts/extract_engine.py` | Pure stdlib engine: `/input/target-fields.json` loader, full paper paragraph/table indexing, 9 extraction guardrails, `verify_extraction.py` generator |
| `scripts/core_guardrails.py` | Shared 5-level quote snapper, numeric token extractor, early non-overwriting checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | 4-level field status, absent-not-zero rule, epistemic stratification & conflict disclosure rules |
| `assets/extract-spec-template.json` | Reusable `extract-spec.json` template |
| `examples/minimal-demo/` | Synthetic `target-fields.json` + paper text covering `reported`, `not_reported`, `source_conflict`, and `speculative` claim typing |
| `tests/test_workflow.py` | Strict E2E test + live `verify_extraction.py` CLI + corrupt PDF quarantine |
| `benchmarks/run_ablation.py` | 6 adversarial probes verifying every guardrail |
