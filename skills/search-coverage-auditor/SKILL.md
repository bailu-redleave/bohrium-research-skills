---
name: search-coverage-auditor
description: Quantitative literature search coverage and omission-analysis engine auditing recall gaps across local scientific documents, Crossref/EuropePMC/publisher snapshots, retained reference graphs, and organizer-local incremental import states. Diagnoses missed synonyms, provider blind spots, unretrieved reference-graph nodes, incremental import cutoffs, and abstract-only availability gaps (coverage-omission-ledger.csv) without claiming live remote coverage, global completeness, or fabricated records. Use when evaluating search recall and systematically uncovering literature omissions.
---

# Search Coverage & Omission Auditor (`v1.0.0`)

Audit literature retrieval recall and diagnose concrete coverage blind spots across local scientific documents, Crossref/EuropePMC/publisher metadata snapshots, retained reference graphs, and organizer-local incremental import states — separating finite-corpus observed coverage from unretrieved omissions (`coverage-omission-ledger.csv`) with zero fabricated live coverage claims.

## Fast 2-Step Workflow

### Step 1: Inventory Local Corpus, Provider Snapshots, Reference Graph & Import States (`init`)

```bash
python3 /skills/weekly-skill/scripts/lit_search_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Inspect which documents were captured by baseline queries vs missed in Crossref/EuropePMC/publisher snapshots, retained reference graphs, or pending organizer-local incremental import states.

### Step 2: Populate Coverage & Omission Spec and Build Verified Bundle (`build`)

Update `/app/work/lit-search-spec.starter.json` -> `/app/work/lit-search-spec.json`:
- **`query_rounds[]`**: Compare baseline recall vs expanded/remediated queries (`initial_recall`, `synonym_expansion`, `reference_graph_snowball`, `precision_filter`, `quality_rerank`) with exact `hits_count`.
- **`local_sources[]`**: Account for 100pct of `/input/` files documenting provider scope and organizer-local `import_state_note`.
- **`ranked_candidates[]`**: List deduplicated discovered/recovered papers (`1..N`, unique normalized DOI) with honest `availability_status`, `merged_sources[]`, `relevance_rationale`, and grounded `verbatim_quote`.
- **`omission_diagnoses[]`** & **`reference_graph_links[]`**: Classify every observed omission (`missed_synonym`, `provider_blind_spot`, `reference_graph_unretrieved`, `incremental_import_cutoff`, `abstract_only_truncation`) with `root_cause` and concrete `remediation_query_or_action` -> emitted to `coverage-omission-ledger.csv`. Populate extra keys in **`contract_fields`**.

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

## Non-Negotiable Coverage Audit Discipline

1. **Finite-Corpus Recall Honesty**: Compute observed coverage strictly over supplied `/input/` documents, provider snapshots, and retained reference graphs — never claim global recall or live remote coverage.
2. **Typed Omission Attribution**: Distinguish query-formulation misses (synonyms/abbreviations) from structural blind spots (provider gaps, unimported incremental states, abstract-only metadata).
3. **Actionable Remediation**: Pair every omission diagnosis with a verifiable follow-up query or snowball rule.
4. **Zero Fabricated Hits**: Never invent unseen papers, full-text details, or live publication status.

## Deliverables Under `/app/output/`

- `result.json`, `lit-search-report.md`, `ranked-candidates.csv`, `coverage-omission-ledger.csv`, `query-and-graph.json`, `operations-log.json`, `validation.json`, and standalone `verify_lit_search.py`

In your final reply, concisely present observed vs missed coverage across providers and reference graphs, typed omission diagnoses and remediation queries, incremental-import boundaries, and `/app/output/` deliverables.
