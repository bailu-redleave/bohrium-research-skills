# Submission Summary — `scientific-reading-integrator` (`v1.0.0`)

- **Target Challenge**: `challenge-a028c71c` — Scientific Literature Reading Integrator
- **Summary**: Read and synthesize scientific papers across full sections, tables, and figure captions into structured, evidence-linked answers — anchoring every claim to exact `paragraph_id` + verbatim quotes, keeping `reported` numbers verbatim, separating `inferred` syntheses, and honestly stating unreported gaps.
- **Scope Guardrail**: Answer strictly from supplied `/input/` files without fabricating unreported parameters or external citations.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
