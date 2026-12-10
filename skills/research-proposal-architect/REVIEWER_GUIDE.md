# Reviewer Guide — `research-proposal-architect`

1. **7-Element Editable Draft**: Emits `/app/output/research-proposal-draft.md` covering all 7 required proposal elements rather than generic outlines.
2. **Closed Alignment & Feasible Arithmetic**: Enforces 1-to-1 RQ -> Objective -> Route -> Milestone -> Outcome closure (`element-alignment-matrix.csv`) and checks milestone bounds (`<= horizon_months`) and budget arithmetic (`sum(cost_items) == reported_total_cost <= budget_cap`).
3. **Actionable Risks & Source Grounding**: Rejects vague fallbacks ("be careful"/"monitor closely") and anchors cited claims via `snap_quote_5level`.
4. **Independent Verification**: Emits `/app/output/verify_research_proposal.py` and passes `unittest` + 6 deterministic ablation probes (`benchmarks/run_ablation.py`).
