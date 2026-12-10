# Reviewer Guide — `tracked-academic-editor` (`v1.0.0`)

1. **Workorder-Bound Minimal Edits** (`scripts/thesis_engine.py`): Reads `/input/organizer-edit-workorder.json`, applies localized edits to sectioned working chapters, grounds every `original_excerpt`, and emits editable `/app/output/chapters/`.
2. **Consistency & Reversibility**: Blocks residual `forbidden_legacy_variants`, exports `chapter-diffs.csv`, and preserves SHA-256 input immutability.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
