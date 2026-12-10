# Reviewer Guide — `academic-lit-retriever`

1. **Multi-Round Query & Graph Audit**: Records query expansion rounds (`query-and-graph.json`), local provider snapshots/import states, and ranked deduplicated candidates (`ranked-candidates.csv`).
2. **Strict Offline Epistemic Discipline**: Blocks duplicate DOIs, non-sequential ranks, ungrounded quotes, and unnegated live-remote/global-novelty overclaims.
3. **Independent Verification**: Generates `/app/output/verify_lit_search.py` and passes `unittest` + 6 deterministic ablation probes (`benchmarks/run_ablation.py`).
