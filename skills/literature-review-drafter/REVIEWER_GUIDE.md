# Reviewer Guide — `literature-review-drafter` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> 4-stage linked review -> `build`) |
| `scripts/review_engine.py` | Pure stdlib engine: corpus inventory, fulltext vs abstract-only tracking, 9 deterministic guardrails, `verify_review.py` reverse-citation verifier generator |
| `scripts/core_guardrails.py` | Shared 5-level quote snapper, early non-overwriting checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | Screening taxonomy, corpus-derived theme rules, 4-level evidence strength & wording calibration rules |
| `assets/review-spec-template.json` | Reusable `review-spec.json` template |
| `examples/minimal-demo/` | Synthetic 4-source corpus featuring full-text empirical agreement, an opposing method study, an abstract-only record, and an excluded off-topic record |
| `tests/test_workflow.py` | Strict E2E test + live `verify_review.py` CLI + corrupt PDF quarantine |
| `benchmarks/run_ablation.py` | 6 adversarial probes confirming guardrail sensitivity |
