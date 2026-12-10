# Reviewer Guide — `paper-to-slides-architect` (`v1.0.0`)

1. **Master-Preserving `.pptx` Engine** (`scripts/ppt_engine.py`): Inspects `/input/` paper, figures, and `.pptx` master/layouts; builds an editable `.pptx` with speaker notes and rendered PDF/PNG previews.
2. **Fidelity & Readability Guardrails**: Enforces exact `slide_count_target`, caps bullets/words per slide, grounds `source_anchors[]` via `snap_quote_5level`, blocks placeholder images and unverified metrics, and verifies openable PPTX XML.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
