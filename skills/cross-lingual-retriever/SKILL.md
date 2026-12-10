---
name: cross-lingual-retriever
description: Bidirectional cross-lingual scientific literature retrieval, controlled domain-terminology expansion with back-translation verification, strict work-vs-view deduplication (collapsing original non-English/English bodies, publisher full translations, English abstract-only views, and exact duplicates under canonical work IDs), source/DOI/version/body_language/attribution provenance preservation, and finite-corpus epistemic guardrails. Use when retrieving and deduplicating multilingual literature corpora across languages such as Portuguese, English, Chinese, Japanese, or German.
---

# Cross-Lingual Literature Retriever (`v1.0.0`)

Retrieve, align, and deduplicate multilingual research literature across bidirectional cross-language queries without double-counting translated or duplicate views as separate works, blurring abstract-only views with full-body originals, losing `source/DOI/version/body_language/attribution` provenance, or overclaiming live coverage, unseen languages, or external new studies.

## Fast 2-Step Workflow

### Step 1: Inventory Multilingual Corpus Views, DOIs & Exact Duplicates (`init`)

```bash
python3 /skills/weekly-skill/scripts/cross_lingual_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/corpus-inventory.csv`. Inspect every local view (original Portuguese/English/non-English bodies, publisher full translations, English abstract-only views, and byte-identical exact duplicates flagged by `sha256_duplicate_of`), extracted DOIs, language cues, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Cross-Lingual Spec & Build Verified Bundle (`build`)

Update `/app/work/cross-lingual-spec.starter.json` -> `/app/work/cross-lingual-spec.json`:
- **`terminology_glossary[]`**: Map source discipline terms to target-language equivalents (`source_term`, `source_language`, `target_equivalents[]`), `translation_method` (`controlled_glossary`, `source_attested`, `back_translation_verified`), `semantic_drift_risk`, and explicit `back_translation_check`.
- **`multilingual_queries[]`**: Record bidirectional per-language queries (`source_language`, `target_language`, `query_expression`, `glossary_terms_used[]`, `matched_work_ids[]`).
- **`corpus_views[]`**: Account for 100pct of `/input/` files preserving `source_rel`, `work_id`, normalized `doi`, `version_role` (`original_body`, `publisher_full_translation`, `english_abstract_only`, `exact_duplicate`, `bilingual_edition`, `metadata_only`, `query_fixture`, `unreadable_quarantined`), `body_language`, `original_language`, `attribution`, `is_duplicate_of`, and `full_body_available`.
- **`canonical_works[]`**: Group all views of the same paper/DOI (including publisher translations, abstract-only views, and exact duplicates) under one canonical `work_id` so unique work count is never inflated; keep `full_text_verified: false` when only an `english_abstract_only` view exists.
- **`mistranslation_audit[]`**: Record false-positive/mistranslation checks, abstract-only bounds, and duplicate collapses with `decision` and `rationale`.
- **`evidence_quotes[]`** & **`contract_fields`**: Anchor verbatim multilingual quotes from `/input/` and populate extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/cross_lingual_engine.py build \
  --spec /app/work/cross-lingual-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Cross-Lingual Epistemic Rules

1. **Work != View (Zero Duplicate Inflation)**: Collapse original bodies, publisher full translations, English abstract-only views, and exact duplicates sharing a DOI or SHA-256 into a single `canonical_work`.
2. **Preserve `source / DOI / version / body_language / attribution`**: Never drop DOIs, blur publisher translations with originals, or omit author/journal/publisher attribution.
3. **Respect Abstract-Only Bounds**: Never claim full-body methods or statistics from an `english_abstract_only` view (`full_body_available: false`).
4. **Finite Local Corpus Discipline**: Never claim live database coverage, unseen-language retrieval, or external new studies beyond `/input/`.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with glossary, bidirectional queries, 100pct view ledger, deduplicated works, mistranslation audit, grounded quotes, and scorecard)
- `cross-lingual-report.md`, `views-ledger.csv`, `works-dedup.csv`, `glossary-and-queries.json`, `operations-log.json`, `validation.json`
- Standalone `verify_cross_lingual.py` (verifies view completeness, exact-duplicate & DOI deduplication, and input SHA-256 immutability)

In your final reply, concisely summarize bidirectional query results, deduplicated work count vs total views, preserved `source/DOI/version/body_language/attribution` mapping, abstract-only and finite-corpus boundaries, and `/app/output/` deliverables.
