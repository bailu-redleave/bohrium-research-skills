# Reviewer Guide — `citation-snowball-tracer` (`v1.0.0`)

## Core Audit Mechanisms

1. **Directed, Datasource-Attributed Citation Edges & Deterministic BFS Path Verification** (`_compute_bfs_from_seeds`, `cmd_build`):
   - Validates every edge has explicit direction (`backward_reference`, `forward_citation`, `co_citation`, `bibliographic_coupling`, `method_or_dataset_link`), `hop_level >= 1`, and `evidence_source`.
   - Verifies every claimed `evidence_paths[]` chain hop-by-hop against `citation_edges[]` starting from a seed paper and emits full BFS shortest paths and in/out degree statistics in `citation-paths.json`.
2. **Cross-Version Identity Resolution & Homonym Disambiguation**:
   - Auto-clusters candidate preprint/conference/journal variants while flagging `possible_homonym_check=True` when identical normalized titles carry distinct DOIs; blocks double-counting merged aliases in `discovered_papers[]`.
3. **Independent Replay Script** (`/app/output/verify_citation_graph.py`):
   - Independently re-verifies every multi-hop path against `citation-edges.csv` and checks SHA-256 input immutability.
