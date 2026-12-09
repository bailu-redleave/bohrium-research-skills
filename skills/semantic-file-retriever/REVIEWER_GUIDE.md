# Reviewer Guide — `semantic-file-retriever` v1.0.0

- `SKILL.md`: Compact 2-command workflow (`init` → `build`) + 6 semantic search, hard-filter, and localization redlines.
- `SUBMISSION.md`: Structured submission summary (`好任务 / 好作品 / 好效果`).
- `scripts/search_engine.py` & `scripts/core_guardrails.py`: 6-dimension file auditor, section/page indexer, 32 KB full corpus digest, hard-filter verifier, and runnable `search_files.py` emitter.
- `tests/test_workflow.py` & `benchmarks/run_ablation.py`: Strict end-to-end tests + 5 adversarial probes.
