# Reviewer Guide — `annotation-knowledge-vault` v1.0.0

- `SKILL.md`: 2-command workflow (`init` → `build`) + 6 annotation/note/retrieval redlines.
- `SUBMISSION.md`: Structured submission summary (`好任务 / 好作品 / 好效果`).
- `scripts/annot_engine.py` & `scripts/core_guardrails.py`: Multi-carrier annotation extraction, 5-level quote grounding, justified-link anti-overlinking guard, and runnable `search_vault.py` generator.
- `tests/test_workflow.py` & `benchmarks/run_ablation.py`: End-to-end strict tests (including live `search_vault.py` CLI queries) + 5 adversarial probes.
