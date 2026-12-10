---
name: citation-snowball-tracer
description: Forward and backward multi-hop citation snowballing, co-citation and bibliographic-coupling discovery, cross-version identity resolution (preprint/conference/journal/supplement), homonym disambiguation, and deterministic BFS shortest-path verification over retained reference graphs and Crossref/EuropePMC/publisher exports. Use when tracing method origins, follow-up improvements, parallel works, and verifiable citation paths from seed papers.
---

# Citation Snowball Tracer (`v1.1.0`)

Trace forward citations, backward references, and methodological parallel works from seed papers — resolving cross-version duplicates (preprint/conference/journal), distinguishing high-citation noise from real methodological lineage, and verifying every multi-hop evidence chain via deterministic BFS.

## Fast 2-Step Workflow

### Step 1: Inventory Citation Graph & Cluster Candidate Identities (`init`)

```bash
python3 /skills/weekly-skill/scripts/citation_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/nodes-inventory.csv`. Inspect the seed paper(s), retained reference/citation graph files, Crossref/EuropePMC/publisher exports, candidate `identity_clusters[]` (check `possible_homonym_check=True` carefully so same-title distinct works are never mis-merged!), and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Citation Graph Spec & Build Verified Bundle (`build`)

Update `/app/work/citation-spec.starter.json` -> `/app/work/citation-spec.json`:
- **`seed_papers[]`**: Identify every seed paper (`paper_id`, `title`, `source_rel`).
- **`citation_edges[]`**: Record every directed edge with `source_paper_id`, `target_paper_id`, `relation_type` (`backward_reference`, `forward_citation`, `co_citation`, `bibliographic_coupling`, `method_or_dataset_link`), `hop_level` (`>= 1`), `evidence_source`, and `context_clue`.
- **`evidence_paths[]`**: Explain how remote papers connect to seeds (`target_paper_id`, `path_nodes[]`, `hop_count`); every hop `(u -> v)` is verified deterministically against `citation_edges[]` starting from a seed paper.
- **`identity_merges[]`**: Collapse true cross-version duplicates (preprint/conference/journal/supplement) with `canonical_paper_id`, `merged_alias_ids[]`, and `merge_evidence`; never double-count merged aliases as separate works in `discovered_papers[]`.
- **`discovered_papers[]`**: Assign every canonical discovered work an explicit `node_role` (`foundational_origin`, `followup_improvement`, `critique_or_replication`, `parallel_method_work`, `bridge_node`, `excluded_noise`) and factual `relevance_rationale`.
- **`stopping_decision`**, **`evidence_quotes[]`**, and **`contract_fields`**: Document multi-hop stopping criterion, missing citation coverage (e.g., recent preprints without forward citations), verbatim quotes, and custom contract keys.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/citation_engine.py build \
  --spec /app/work/citation-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Citation & Scope Rules

1. **Direction & Datasource Attribution**: Every edge must declare its exact direction/relation type and verifiable `/input/` datasource — never emit undirected or unattributed edges.
2. **Verified Multi-Hop Paths Only**: Every step in `evidence_paths[]` must correspond to a real edge in `citation_edges[]`.
3. **Clean Identity Resolution**: Merge true preprint/conference/journal variants with evidence; separate homonyms cleanly; never double-count merged aliases.
4. **Finite Local-Graph Honesty**: Never claim live remote citation API coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with seeds, directed edges, BFS paths, identity merges, node roles, stopping decision, and scorecard)
- `citation-report.md`, `citation-edges.csv`, `citation-paths.json`, `operations-log.json`, `validation.json`
- Standalone `verify_citation_graph.py` (verifies edge table, multi-hop paths from seeds, and input SHA-256 immutability)

In your final reply, concisely present the seed-centered lineage (backward foundational origins, forward improvements/critiques, parallel method works), key verified multi-hop paths, identity merges/homonym resolutions, coverage gaps, and `/app/output/` deliverables.
