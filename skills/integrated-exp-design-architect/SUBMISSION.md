# Submission Summary — `integrated-exp-design-architect` (`v1.0.1`)

- **Target Challenge**: `challenge-a57a8549` — Integrated Experimental Design Architect
- **Summary**: Build and compare three versioned candidate experimental plans (`v1`/`v2`/`v3`) under explicit prospective resource/price/booking contracts — verifying real cost and schedule arithmetic, finite parameter domains, confounder-mapped controls, and stop-loss fallbacks while keeping prospective planning scenarios distinct from actual lab runs, vendor quotes, safety approvals, or measured future responses.
- **Scope Guardrail**: Planning scenarios are strictly prospective: never claim actual lab runs, live vendor quotes, safety approvals, or measured future responses.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
