# Local Deterministic Ablation Benchmark — `academic-lit-retriever`

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | Empty `query_expression` in `query_rounds[]` | Blocked by `multi_round_query_provenance` (`rc != 0`) |
| 2 | Local snapshot / import-state file omitted from `local_sources[]` | Blocked by `local_sources_and_import_state` (`rc != 0`) |
| 3 | Duplicate DOI across two ranked candidates | Blocked by `dedup_and_ranked_candidates` (`rc != 0`) |
| 4 | Non-sequential rank ordering (`1, 3`) | Blocked by `dedup_and_ranked_candidates` (`rc != 0`) |
| 5 | Fabricated verbatim quote absent from `/input/` | Blocked by `evidence_quote_grounding` (`rc != 0`) |
| 6 | Unnegated live-remote / global-novelty overclaim | Blocked by `no_live_remote_or_novelty_overclaim` (`rc != 0`) |
