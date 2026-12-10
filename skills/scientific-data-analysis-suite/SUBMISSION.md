# Submission Summary — `scientific-data-analysis-suite` (`v1.0.0`)

- **Target Challenge**: `challenge-95620c56` — Scientific Data Analysis Suite
- **Summary**: Execute end-to-end deterministic statistical analysis and read-only SQLite querying on attributed scientific datasets (e.g., UCI Concrete `1030`, Iris Bezdek variant `150`, Wine `178`) — reconciling exact `N`, checking assumptions, reporting effect sizes with 95% CIs and Holm-adjusted p-values, and blocking causal overclaims, baseline relabeling, or unauthorized approval claims.
- **Scope Guardrail**: Original paper cases and legacy baselines are never relabeled as this new dataset version; never claim that Lin approved these new cases.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
