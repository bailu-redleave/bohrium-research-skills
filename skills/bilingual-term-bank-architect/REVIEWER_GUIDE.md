# Reviewer Guide — `bilingual-term-bank-architect` (`v1.0.0`)

1. **7-File Contract & 3-Mode Engine** (`scripts/term_bank_engine.py`): Supports `build`, `audit`, and `maintain`, emitting `terms.json`, `pending.json`, `sources.json`, `evidence.json`, `changes.json`, `run-log.json`, and `summary.md`.
2. **Verbatim Evidence & Lineage Guardrails**: Enforces verbatim quotes via `snap_quote_5level`, routes under-evidenced terms to `pending.json`, and tracks existing `term_id` lineage.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
