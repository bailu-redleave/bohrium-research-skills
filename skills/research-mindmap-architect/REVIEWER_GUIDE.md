# Reviewer Guide — `research-mindmap-architect`

1. **Multi-Format Editable Outputs**: Emits `mindmap.svg` (layered XML vector with epistemic legend + optional PNG/PDF preview), `mindmap.mmd`, `mindmap-outline.md`, `nodes-ledger.csv`, and `edges-ledger.csv`.
2. **Structural & Epistemic Integrity**: Enforces single root, zero cycles/orphans, valid typed edges, and 5-level lossless quote grounding on every `fact` node.
3. **Independent Verification**: Generates `/app/output/verify_mindmap.py` and passes `unittest` + 6 deterministic ablation probes (`benchmarks/run_ablation.py`).
