# Submission Summary — `literature-retrieval-suite` (`v1.0.1`)

- **Target Challenge**: `challenge-baddb1f9` — Literature Retrieval & Screening Suite
- **Summary**: Execute auditable, reproducible literature retrieval and all-record screening over fixed local research snapshots (e.g., nine real attributed papers) — preserving exact DOI/metadata dedup provenance, clearly distinguishing synthetic duplicate/conflict input fixtures from expected answers, and never claiming live remote searches, global recall, or fabricated human review.
- **Scope Guardrail**: Finite snapshot only: never claim live remote databases, global recall, or fabricated human review; treat synthetic duplicate/conflict exports in search09 strictly as input fixtures.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
