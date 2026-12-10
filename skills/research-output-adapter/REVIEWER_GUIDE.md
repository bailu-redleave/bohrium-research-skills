# Reviewer Guide — `research-output-adapter`

1. **Audience-Ready Editable Output**: Emits `adapted-output.md`, `adaptation-change-log.csv`, and `adaptation-audit.json`.
2. **Evidence & Caveat Protection**: Enforces `must_keep` marker retention, acronym expansion, verbatim numeric fidelity, word/char limits, and anti-hype/anti-causal-inflation guardrails.
3. **Independent Verification**: Generates `/app/output/verify_adaptation.py` and passes `unittest` + 6 deterministic ablation probes (`benchmarks/run_ablation.py`).
