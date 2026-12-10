# Submission Summary — `scientific-overview-figure-studio` (`v1.0.0`)

- **Target Challenge**: `challenge-38e0cc33` — Scientific Overview Figure Creation & Editing Studio
- **Summary**: Create and source-preservingly edit publication-grade `scientific_overview` schematics, primary biological figures (`figure03`), and real-data charts — exporting editable `.svg`, vector `.pdf`, and 300-DPI `.png` with Okabe-Ito accessibility and verbatim source grounding while respecting that scientific judgement remains independent of technical export checks.
- **Scope Guardrail**: Ground `figure03` in primary biological sources and charts in actual source data; real editable SVG/PNG/PDF and source-preserving SVG edits required.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
