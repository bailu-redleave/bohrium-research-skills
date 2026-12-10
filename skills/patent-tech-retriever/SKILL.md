---
name: patent-tech-retriever
description: Source-grounded patent and technical literature retrieval, canonical patent number normalization (US/WO/EP/CN/JP/KR with kind codes), non-exhaustive family-link accounting, source-located claim-version & WO merged-OCR boundary preservation, offline legal-status epistemic discipline, and 3-tier data-authorization governance. Use when analyzing patent corpora, USPTO facsimiles, WO OCR texts, and comparison scientific papers.
---

# Patent & Technical Literature Retriever (`v1.0.1`)

Retrieve, normalize, and audit patents alongside scientific comparison literature without conflating publication/application/grant numbers, overclaiming exhaustive families or equal claim scope, fabricating live official legal status, or erasing WO merged-OCR text boundaries.

## Fast 2-Step Workflow

### Step 1: Inventory Patent Corpus, Facsimiles & Papers (`init`)

```bash
python3 /skills/weekly-skill/scripts/patent_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/corpus-inventory.csv`. Inspect every patent record, USPTO PDF facsimile, WO OCR text (`wo_ocr_hint=True`), scientific comparison paper, auto-extracted normalized patent numbers, IPC/CPC codes, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Patent Spec & Build Verified Bundle (`build`)

Update `/app/work/patent-spec.starter.json` -> `/app/work/patent-spec.json`:
- **`search_queries[]`**: Separate `number_lookup`, `topic_ipc_cpc`, and `scientific_literature` queries explicitly with `query_expression` and `ipc_cpc_codes[]`.
- **`corpus_documents[]`**: Account for 100% of files in `corpus-inventory.csv` with `document_type`, `authorization_tier` (`green_public`, `yellow_restricted_metadata_only`, `red_prohibited_or_paywalled`), and distinct `publication_number`, `application_number`, `grant_number`, and `priority_number` (never conflate `A1`/`A2` publications into `grant_number`).
- **`patent_families[]`**: Record observed links with `family_basis` (`observed_links_only`, `simple_priority_observed`, or `extended_citation_observed`), keeping `exhaustive_family_claimed: false` and `equal_claim_scope_assumed: false`.
- **`claim_versions[]`**: Anchor each claim set to `patent_id`, `version_stage` (`published_application`, `granted_patent`, `wo_ocr_merged`), `source_rel`, and explicit `ocr_boundary_note` whenever WO merged-OCR artifacts appear.
- **`legal_status_checks[]`**: Report `legal_status_source`, `snapshot_date`, and `current_official_legal_status: "unknown_offline"` (or `historical_snapshot_only`) — never extrapolate live official register validity from offline snapshots or third-party mirrors.
- **`evidence_quotes[]`** & **`contract_fields`**: Anchor key verbatim quotes from `/input/` and populate custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/patent_engine.py build \
  --spec /app/work/patent-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Patent Epistemic Rules

1. **No Number/Date Conflation**: Keep publication, application, grant, and priority numbers/dates strictly separated with exact kind codes.
2. **Observed Links != Exhaustive Family / Equal Claim Scope**: Explicitly bound family conclusions to observed input links and document claim differences by source version.
3. **Retain WO Merged-OCR Boundaries**: Flag OCR noise/column merges explicitly in `ocr_boundary_note` rather than silently inventing clean claim clauses.
4. **Offline Legal Status & Non-Legal-Advice Boundary**: State `current_official_legal_status = unknown_offline` without live official registry verification; never render FTO clearance, infringement verdicts, or paywall-bypass actions.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with queries, normalized corpus ledger, observed families, source-located claims, legal-status bounds, grounded quotes, and scorecard)
- `patent-report.md`, `patent-ledger.csv`, `family-and-claims.json`, `operations-log.json`, `validation.json`
- Standalone `verify_patent_audit.py` (verifies ledger completeness, non-exhaustive family boundary, and input SHA-256 immutability)

In your final reply, concisely summarize normalized patent vs scientific findings, observed family links (with non-exhaustive/non-equal-scope caveats), source-located claim versions and WO OCR boundaries, offline legal-status limits, authorization tiers, and `/app/output/` deliverables.
