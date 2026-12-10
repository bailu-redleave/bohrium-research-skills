# Reviewer Guide — `writing-benchmark-evaluator` (`v1.0.0`)

1. **Dual-Mode Benchmark Governance** (`scripts/bench_eval_engine.py`): Supports `benchmark_draft_only` (authoring without synthetic candidate scores) and `evaluate_candidate_outputs` (traceable 0/1/2 scoring with exact arithmetic).
2. **Verbatim Grounding & Immutability**: Grounds every item card's `evidence_quote` via `snap_quote_5level` and verifies SHA-256 input immutability.
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
