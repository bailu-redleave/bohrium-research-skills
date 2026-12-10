# Reviewer Guide — `defensive-hedging-cleaner` (`v1.0.0`)

1. **Hedge vs Boundary Separation** (`scripts/hedging_audit_engine.py`): Flags strawman-then-deny, phantom-confounder, and repetitive self-undermining candidates while protecting genuine boundaries and negative results.
2. **Deterministic Fidelity Guardrails**: Enforces protected numbers, protected boundaries, byte-exact locked spans, `no_edit_needed` support, and unified DW02 JSON (`case_id`, `result.text`, `evidence`, `status`, `uncertainties`).
3. **Verification**: Run `python3 tests/test_workflow.py` and `python3 benchmarks/run_ablation.py`.
