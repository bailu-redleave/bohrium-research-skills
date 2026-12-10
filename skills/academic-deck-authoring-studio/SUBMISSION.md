# Submission Summary — `academic-deck-authoring-studio` (`v1.0.0`)

- **Target Challenge**: `ppt-9508e25f` — Academic Presentation Authoring Studio
- **Summary**: Author, adapt, or locally edit openable academic `.pptx` presentations using organizer master/layout templates and starting decks — honoring fixed audience, time, and slide-count constraints, grounding every metric and claim verbatim in `/input/`, and emitting rendered PDF/PNG previews without claiming technical checks certify scientific quality.
- **Scope Guardrail**: Technical file and XML checks verify openability and grounding only; never claim they certify presentation science or quality.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
