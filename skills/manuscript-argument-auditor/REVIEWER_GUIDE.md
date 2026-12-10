# Reviewer Guide — `manuscript-argument-auditor` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> 6-facet audit -> `build`) |
| `scripts/audit_engine.py` | Pure stdlib engine: full manuscript parser, cross-section numeric map, 9 deterministic review guardrails, `verify_audit.py` generator |
| `scripts/core_guardrails.py` | Shared 5-level quote snapper, numeric token extractor, early non-overwriting checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | 6-facet taxonomy, 4-tier severity rubric, dual-anchor consistency rules, anti-false-positive protocol |
| `assets/audit-spec-template.json` | Reusable `audit-spec.json` template |
| `examples/minimal-demo/` | Synthetic full-structure mini-manuscript with a genuine Abstract-vs-Results numerical inconsistency, a correlation-to-causation overclaim in Discussion, AND a deliberate cited control claim that must NOT be false-positived |
| `tests/test_workflow.py` | Strict E2E test + live `verify_audit.py` CLI + corrupt PDF quarantine |
| `benchmarks/run_ablation.py` | 6 adversarial probes verifying every review guardrail |
