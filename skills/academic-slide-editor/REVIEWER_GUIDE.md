# Reviewer Guide — `academic-slide-editor` (`v1.0.0`)

1. **Localized Editing & Master Protection** (`scripts/ppt_engine.py`): Supports `edit_existing` (targeted updates + `slide-diff-ledger.json` leaving untouched slides intact) and `from_template` authoring.
2. **Fidelity & Readability Guardrails**: Enforces density limits, verbatim metrics, real `/input/` figures, `snap_quote_5level` source anchors, and openable PPTX XML verification.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
