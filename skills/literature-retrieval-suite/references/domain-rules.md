# Academic Literature Retrieval Domain Rules

1. Record iterative query rounds (`initial_recall`, `synonym_expansion`, `precision_filter`, `reference_graph_snowball`, `quality_rerank`) in `query_rounds[]`.
2. Account for 100pct of local documents, Crossref/EuropePMC/publisher responses, retained reference graphs, and organizer-local incremental import states in `local_sources[]`.
3. Deduplicate candidates by normalized DOI across all snapshots and emit monotonic ranks `1..N` with honest `availability_status`.
4. Never claim live remote database coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.
