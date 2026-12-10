# Reviewer Guide — `reading-benchmark-evaluator` (`v1.0.0`)

## Core Verification Mechanisms

1. **Gradable Item Cards & Lossless Quote Grounding** (`scripts/bench_eval_engine.py`):
   - Enforces explicit `0`, `1`, and `2` scoring criteria per item card and grounds every `evidence_quote` verbatim against `/input/` text via `snap_quote_5level`.
2. **Strict 0/1/2 Scoring, Arithmetic & Failure-Case Coverage**:
   - Validates integer scores in `{0, 1, 2}`, verifies `reported_total_score` and `reported_max_score` against exact item sums, requires every `< 2` item to appear in `failure_cases[]`, and requires explicit `version_diff.historical_scores_comparable`.
3. **Source Byte Immutability & Epistemic Scope Boundaries**:
   - Re-hashes every `/input/` file on build, blocks claiming synthetic checker logs are official DSH scores or independent semantic validation (or that paragraph/table text is PDF-pixel gold), and ships standalone `/app/output/verify_benchmark.py`.
