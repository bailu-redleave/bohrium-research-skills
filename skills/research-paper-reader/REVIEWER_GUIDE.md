# Reviewer Guide — `research-paper-reader` (`v1.0.0`)

1. **Multi-Format Extraction & Paragraph Grounding** (`scripts/qa_engine.py`): Parses JSON/MD/TXT/DOCX/XML/HTML/TeX and PDF files into numbered paragraphs and anchors every claim via `snap_quote_5level`.
2. **Numeric & Epistemic Fidelity**: Distinguishes `reported` vs `inferred` claims, verifies reported numbers against cited paragraphs, and honestly logs `insufficient_evidence` / `unanswered_parts`.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
