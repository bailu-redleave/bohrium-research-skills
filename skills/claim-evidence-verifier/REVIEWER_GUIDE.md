# Reviewer Guide — `claim-evidence-verifier` v1.0.0

## Package Layout

- `SKILL.md`: Compact 2-command Agent workflow (`init` → evidence modeling → `build`) + 6 scientific verification redlines.
- `scripts/verify_engine.py`: Zero-dependency Python 3.9+ indexing, candidate retrieval, 10-check deterministic auditing, and deliverable rendering engine.
- `scripts/core_guardrails.py`: Shared strict JSON parser, 5-level quote grounder (`snap_quote_5level`), numeric token extractor, early checkpoint manager, and JSON Schema contract validator.
- `references/domain-rules.md`: Four-level verdict decision matrix, compound aggregation rules, and academic reading traps.
- `assets/verify-spec-template.json`: Annotated schema template for `/app/work/verify-spec.json`.
- `examples/minimal-demo/`: Self-contained synthetic example (clearly labeled synthetic; never formal evaluation data).
- `benchmarks/run_ablation.py` & `tests/test_workflow.py`: Automated adversarial guardrail probes and end-to-end unit tests.

## Quick Verification Commands

```bash
python3 scripts/verify_engine.py --help
python3 -m unittest discover -s tests -v
python3 benchmarks/run_ablation.py
```
