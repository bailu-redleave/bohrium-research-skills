# Deterministic Citation-Graph Ablation Benchmark (`citation-snowball-tracer`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Unattributed Citation Edge Caught**: Omitting `evidence_source` on a directed edge -> `directed_edges_attributed = WARN`.
2. **Hallucinated Multi-Hop Path Caught**: Claiming a 2-hop path `SEED_01 -> PHANTOM_NODE -> HOP2_01` absent from `citation_edges[]` -> `bfs_paths_verified = WARN`.
3. **Merged Alias Double-Counting Caught**: Listing merged preprint alias `FOLLOW_01_PREPRINT` as a separate `followup_improvement` in `discovered_papers[]` -> `identity_resolution_dedup = WARN`.
4. **Missing Stopping Justification Caught**: Leaving `stopping_decision.justification` blank -> `explicit_stopping_rule = WARN`.
5. **Fabricated Quote Caught**: Supplying a quote absent from `seed_paper_notes.md` -> `evidence_quote_grounding = WARN`.
6. **Unnegated Live-Remote / Global-Coverage Overclaim Caught**: Claiming `"live remote citation API with global citation completeness guaranteed"` -> `no_scope_overclaim_guard = WARN` (while honest negated disclaimers pass).

Run:

```bash
python3 benchmarks/run_ablation.py
```
