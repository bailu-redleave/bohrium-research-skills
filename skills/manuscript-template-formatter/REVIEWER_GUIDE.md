# Reviewer Guide — `manuscript-template-formatter` (`v1.0.0`)

1. **Openable `Liberation Serif` `.docx` Generation** (`scripts/format_engine.py`): Produces valid OOXML `.docx` (`word/document.xml` + `word/styles.xml`) using supplied `Liberation Serif`, self-verifies ZIP/XML integrity, and renders PDF/PNG previews when `soffice` is present.
2. **Lossless Content & Numeric Guardrails**: Verifies zero lost literal numbers (`check_literal_numbers_preserved`), blocks content truncation, rejects unavailable proprietary font declarations, and checks figure/table cross-reference integrity.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
