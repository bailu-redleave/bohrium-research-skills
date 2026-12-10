# Submission Summary — `iterative-lit-search-agent` (`v1.0.0`)

- **Target Challenge**: `agent-7d0e6569` — Iterative Literature Search Agent
- **Summary**: Run transparent, multi-iteration literature retrieval across local Crossref/EuropePMC/publisher response snapshots and retained reference graphs — logging every query iteration, cross-provider overlap, DOI dedup merge, and organizer-local incremental import cutoff without claiming live remote coverage, global novelty, or unseen full text.
- **Scope Guardrail**: Respect finite local snapshots and incremental import cutoffs; never claim live remote coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
