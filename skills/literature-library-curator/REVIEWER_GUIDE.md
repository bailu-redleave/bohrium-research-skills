# Reviewer Guide — `literature-library-curator` v1.0.0

- `SKILL.md`: 2-command workflow (`init` → `build`) + 6 curation & non-destructive rollback redlines.
- `SUBMISSION.md`: Structured submission summary (`好任务 / 好作品 / 好效果`).
- `scripts/curator_engine.py` & `scripts/core_guardrails.py`: Real filesystem materialization, SHA-256 integrity, version/dedup clustering, runnable `rollback.py` emitter, and 10 deterministic guardrails.
- `tests/test_workflow.py` & `benchmarks/run_ablation.py`: End-to-end idempotency, rollback verification, and 5 adversarial probes.
