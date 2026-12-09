# Reviewer Guide — `versioned-kb-qa` v1.0.0

- `SKILL.md`: 2-command workflow (`init` → `build`) + 6 versioned Q&A & abstention redlines.
- `SUBMISSION.md`: Structured submission summary (`好任务 / 好作品 / 好效果`).
- `scripts/kb_qa_engine.py` & `scripts/core_guardrails.py`: Pure stdlib file/version/hash auditor, full corpus-digest generator, 5-level quote grounder, and deterministic guardrails.
- `tests/test_workflow.py` & `benchmarks/run_ablation.py`: Strict end-to-end tests + 5 adversarial probes.
