# Submission Summary — `research-paper-reader` (`v1.0.0`)

- **Target Challenge**: `challenge-f730fc37` — Research Paper Reader
- **Architecture**: Python 3.9+ multi-format evidence-linked paper reading engine (`scripts/qa_engine.py`, `scripts/core_guardrails.py`) supporting JSON/MD/TXT/CSV/TSV/DOCX/XML/HTML/TeX + native PDF (silent PyMuPDF/pdftotext), numbered-paragraph extraction, cross-section retrieval, `reported` vs `inferred` claim stratification, 5-level verbatim quote grounding (`snap_quote_5level`), numeric fidelity verification, and standalone `verify_qa.py`.
- **Verification**: Clean-room 14-gate `preflight_skill.py`, E2E unit tests (`tests/test_workflow.py`), and 6-probe guardrail ablation (`benchmarks/run_ablation.py`).
