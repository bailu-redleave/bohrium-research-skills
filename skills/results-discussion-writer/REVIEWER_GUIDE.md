# Reviewer Guide — `results-discussion-writer` (`v1.0.0`)

1. **Results vs Discussion Separation** (`scripts/paper_writer_engine.py`): Separates verbatim numeric reporting (Results) from calibrated mechanistic interpretation, literature comparison, and limitations (Discussion).
2. **Tri-Directional Alignment & Epistemic Guards**: Verifies literal numbers against `/input/` tables/captions, grounds cited comparison papers via `snap_quote_5level`, and blocks causal overclaims.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
