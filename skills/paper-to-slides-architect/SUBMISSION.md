# Submission Summary — `paper-to-slides-architect` (`v1.0.0`)

- **Target Challenge**: `ppt-c7b80f0d` — From Research Paper to Academic Presentation
- **Architecture**: Zero-dependency Python 3.9+ core (`scripts/ppt_engine.py`, `scripts/core_guardrails.py`) with automatic `python-pptx` master/layout-preserving deck generation (plus valid pure-stdlib OpenXML `.pptx` fallback) and optional headless LibreOffice PDF + per-slide PNG preview rendering.
- **Guardrails**: Fixed audience/time/slide-count enforcement, anti-wall-of-text readability caps, per-slide `snap_quote_5level` source-anchor & verbatim numeric grounding, real `/input/` figure binding (zero placeholders), speaker notes & diff ledger, honest technical-vs-scientific scope boundary, and standalone `verify_pptx_deck.py`.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
