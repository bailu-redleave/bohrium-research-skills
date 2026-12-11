---
name: literature-retrieval-suite
description: "Finite-snapshot scientific literature retrieval, query translation, all-record screening, and deduplication suite for fixed research questions over attributed local paper sets — tracking exact candidate/screened counts, separating synthetic duplicate/conflict fixtures from expected answers, and strictly preventing live database or global-recall overclaims."
---

# Literature Retrieval & Screening Suite (`literature-retrieval-suite` v1.0.1)

Execute reproducible multi-round literature retrieval, synonym expansion, cross-provider DOI deduplication, and evidence-linked ranking over local scientific documents, Crossref/EuropePMC/publisher snapshots, retained reference graphs, and organizer-local incremental import states — preserving strict offline epistemic bounds.

## Fast 2-Step Workflow

### Step 1: Inventory Documents, Provider Snapshots, Reference Graph & Import States (`init`)

```bash
python3 /skills/weekly-skill/scripts/lit_search_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Inspect every scientific document, Crossref/EuropePMC/publisher metadata snapshot, retained reference graph, organizer-local incremental import state, extracted DOIs, and `/input/case.json` `output_contract`.

### Step 2: Populate Retrieval Spec & Build Verified Bundle (`build`)

Update `/app/work/lit-search-spec.starter.json` -> `/app/work/lit-search-spec.json`:
- **`query_rounds[]`**: Record iterative rounds (`initial_recall`, `synonym_expansion`, `precision_filter`, `reference_graph_snowball`, `quality_rerank`) with `query_expression`, `expansion_terms[]`, `source_snapshots[]`, and `hits_count`.
- **`local_sources[]`**: Account for 100pct of `/input/` files tagging `source_type` (`scientific_document`, `crossref_snapshot`, `europepmc_snapshot`, `publisher_response`, `reference_graph`, `incremental_import_state`, `query_brief`, `unreadable_quarantined`) and explicit `import_state_note`.
- **`ranked_candidates[]`**: Output strictly sequential ranks (`1..N`) with deduplicated normalized `doi` across providers, verified metadata (`title`, `authors`, `year`, `venue`), `merged_sources[]`, honest `availability_status` (`full_text_local`, `abstract_or_metadata_only`, `reference_graph_only`, `unavailable_or_paywalled`), `relevance_score`, `relevance_rationale`, `source_rel`, and `verbatim_quote` (grounded via `snap_quote_5level`).
- **`reference_graph_links[]`**, **`omissions_and_limits[]`** & **`contract_fields`**: Capture snowball edges, explicit empty-hit/import-state boundaries, and extra keys required by `/input/case.json`.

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

## Non-Negotiable Retrieval Epistemic Rules

1. **Deduplicate Across Providers**: Collapse overlapping Crossref, EuropePMC, publisher, and local-PDF records sharing a DOI into one ranked candidate listing `merged_sources[]`.
2. **Honest Availability Bounds**: Never claim full-text verification for `abstract_or_metadata_only` or `reference_graph_only` items.
3. **Explicit Local Import States**: Report organizer-local incremental import states and missing records honestly without fabricating unseen hits.
4. **No Live Remote / Global Novelty Overclaims**: Never claim live remote database coverage, global novelty/latest-publication completeness, or fabricated citation/peer-review status.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with query rounds, local sources, ranked deduplicated candidates, reference graph links, omissions, and scorecard)
- `lit-search-report.md`, `ranked-candidates.csv`, `query-and-graph.json`, `operations-log.json`, `validation.json`
- Standalone `verify_lit_search.py` (verifies sequential ranks, DOI uniqueness, and input SHA-256 immutability)

In your final reply, concisely summarize multi-round query progression, deduplicated ranked candidates with DOI/availability provenance, reference-graph and incremental-import-state boundaries, and `/app/output/` deliverables.

> **Organizer Scope Guard (challenge-baddb1f9)**: Finite snapshot only: never claim live remote databases, global recall, or fabricated human review; treat synthetic duplicate/conflict exports in search09 strictly as input fixtures.
