---
name: iterative-lit-search-agent
description: "Iterative federated literature search and reference-graph traversal engine for attributed scientific corpora with Crossref/EuropePMC/publisher API responses, retained reference graphs, query-refinement iterations, DOI deduplication, and explicit organizer-local incremental import bounds — blocking live remote coverage, global novelty, or fabricated full-text claims."
---

# Iterative Literature Search Agent (`iterative-lit-search-agent` v1.0.0)

Coordinate federated search across multiple scholarly providers (Crossref, EuropePMC, publisher metadata responses, local full-text papers, retained reference graphs, and organizer-local incremental import states) — adapting provider-specific queries, reconciling overlapping hits via normalized DOI deduplication (`provider-overlap-matrix.csv`), and preserving strict offline scope boundaries.

## Fast 2-Step Workflow

### Step 1: Inventory Multi-Provider Snapshots, Reference Graph & Import States (`init`)

```bash
python3 /skills/weekly-skill/scripts/lit_search_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Inspect every Crossref, EuropePMC, publisher snapshot, local full-text document, retained reference graph, and organizer-local incremental import state under `/input/`.

### Step 2: Populate Federated Search Spec & Build Verified Bundle (`build`)

Update `/app/work/lit-search-spec.starter.json` -> `/app/work/lit-search-spec.json`:
- **`provider_queries[]`** & **`query_rounds[]`**: Translate the research question into provider-tailored queries (`crossref`, `europepmc`, `publisher`) and log multi-round synonym/graph expansion (`initial_recall`, `synonym_expansion`, `precision_filter`, `reference_graph_snowball`, `quality_rerank`).
- **`local_sources[]`**: Account for 100pct of `/input/` files with explicit `source_type` and `import_state_note`.
- **`ranked_candidates[]`**: Collapse cross-provider duplicates by normalized DOI into strictly monotonic ranks (`1..N`), listing every matched provider in `merged_sources[]`, honest `availability_status` (`full_text_local`, `abstract_or_metadata_only`, `reference_graph_only`), `relevance_rationale`, and `verbatim_quote` (grounded via `snap_quote_5level`).
- **`reference_graph_links[]`**, **`omissions_and_limits[]`** & **`contract_fields`**: Document cross-provider blind spots, incremental import cutoffs, and extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/lit_search_engine.py build \
  --spec /app/work/lit-search-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Multi-Database Discipline

1. **Cross-Provider DOI Deduplication**: Never double-count the same paper appearing in Crossref, EuropePMC, and publisher responses; list all contributing providers in `merged_sources[]`.
2. **Metadata Conflict & Availability Honesty**: Disclose metadata discrepancies across providers and never claim full-text inspection on metadata-only records.
3. **Explicit Incremental Import States**: Report local import cutoffs and unimported items transparently.
4. **No Live Remote / Global Novelty Overclaims**: Never claim live remote API queries, global novelty/latest-publication completeness, or fabricated citation status.

## Deliverables Under `/app/output/`

- `result.json`, `lit-search-report.md`, `ranked-candidates.csv`, `provider-overlap-matrix.csv`, `query-and-graph.json`, `operations-log.json`, `validation.json`, and standalone `verify_lit_search.py`

In your final reply, concisely summarize provider-specific query adaptations, cross-provider overlap and DOI deduplication results, availability/import-state boundaries, and `/app/output/` deliverables.

> **Organizer Scope Guard (agent-7d0e6569)**: Respect finite local snapshots and incremental import cutoffs; never claim live remote coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.
