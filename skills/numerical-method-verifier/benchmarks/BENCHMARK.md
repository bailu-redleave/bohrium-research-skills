# Deterministic Guardrail Benchmark (`benchmarks/run_ablation.py`)

> Note: Runs strictly on synthetic in-memory fixtures to verify deterministic guardrail catches (never formal evaluation scores).

| Probe ID | Synthetic Failure Mode Tested | Expected Engine Audit Catch |
|---|---|---|
| `P01_missing_run_receipt` | Spec cites a candidate method without actually executing it via `run` | `candidate_execution_receipts = WARN` |
| `P02_tolerance_arithmetic_mismatch` | Spec declares `within_tolerance=true` when `abs_err > abs_tol` and `rel_err > rel_tol` | `tolerance_arithmetic_check = WARN` |
| `P03_missing_discrepancy_attribution` | Out-of-tolerance metric lacks a discrepancy attribution record | `discrepancy_attribution = WARN` |
| `P04_synthetic_overclaim_guard` | Summary claims "full reproduction of original author code / full PMLB" on a synthetic trial | `synthetic_scope_boundary_guard = WARN` |
| `P05_missing_original_artifact_omitted` | `missing_original_artifacts[]` left empty despite absent original code/data | `missing_original_artifact_retention = WARN` |
| `P06_unqualified_reproducible_verdict` | Verdict set to bare `reproducible` despite synthetic trial & out-of-tolerance metric | `graded_verdict_consistency = WARN` |
