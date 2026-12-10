# Reviewer Guide — `evidence-based-academic-writer` (`v1.0.0`)

1. **Claim-to-Evidence Binding** (`scripts/paper_writer_engine.py`): Ground every substantive claim to a verbatim `/input/` passage via `snap_quote_5level` and audit every citation in `citation-claim-audit.csv`.
2. **Epistemic Calibration & Numeric Fidelity**: Enforces literal numeric preservation (`check_literal_numbers_preserved`), explicit conflict/uncertainty flags, and blocks correlational-to-causal overclaims.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
