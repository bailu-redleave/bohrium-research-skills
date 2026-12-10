# Reviewer Guide — `ai-feature-fidelity-rewriter` (`v1.0.0`)

1. **DOCX Target & Comment Extraction** (`scripts/fidelity_rewrite_engine.py`): Reads paragraphs, tables, yellow highlights, `word/comments.xml`, and `case_specific_instruction`.
2. **Deterministic Fidelity Guardrails**: Enforces literal number preservation, citation preservation, locked-term protection, research-status anti-upgrade, and authorized target scope.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
