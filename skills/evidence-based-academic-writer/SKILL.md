---
name: evidence-based-academic-writer
description: Evidence-based academic writing engine enforcing paragraph-level claim-to-source binding, bibliographic identity verification against `/input/`, four-level epistemic strength calibration (never upgrading correlations or small-sample studies into causal or consensus claims), explicit conflicting-evidence preservation, verbatim numeric fidelity, and reproducible claim-evidence audit tables (`citation-claim-audit.csv`, `verify_paper_draft.py`). Use when writing or revising literature-grounded academic prose where every substantive claim must trace to exact source excerpts.
---

# Evidence-Based Academic Writer (`v2.0.0`)

Write and audit literature-grounded academic prose where every substantive claim is explicitly bound to verified `/input/` source excerpts — enforcing bibliographic identity checks, proportional epistemic calibration (association vs causation, single small-sample study vs consensus), conflict preservation, verbatim numeric fidelity, and reproducible claim-evidence ledgers without inventing references or live database lookups.

## Fast 2-Step Workflow

### Step 1: Index Source Literature, Passages, Numbers & Metadata (`init`)

```bash
python3 /skills/weekly-skill/scripts/paper_writer_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/materials-inventory.csv`. Inspect every source paper, bibliographic record, paragraph excerpt, quantitative result, conflict across studies, and `/input/case.json` `output_contract`.

### Step 2: Populate Evidence-Bound Writing Spec & Build Verified Bundle (`build`)

Update `/app/work/paper-spec.starter.json` -> `/app/work/paper-spec.json`:
- **`material_index[]`**: Account for 100pct of `/input/` sources with `role` (`reference_source`, `experiment_data`, `manuscript_outline`, `lab_note`, `unreadable_quarantined`) and `target_sections[]`.
- **`manuscript_sections`**: Draft complete editable academic prose across the required sections (`abstract`, `introduction`, `methods`, `results`, `discussion`, `limitations`, `conclusions`, `references`, `data_availability`). Match tone strictly to evidence strength; mark unsupported items with `[MISSING_MATERIAL_FLAG: ...]` rather than guessing.
- **`citation_claim_map[]`**: Bind EVERY substantive claim to its supporting citation key, exact `source_rel`, verified `doi_or_id`, `verification_status` (`verified_in_input`, `missing_from_input_flagged`, `mismatch_flagged`), and verbatim supporting quote — preserving scope boundaries, sample sizes, and conflicting findings.
- **`figure_table_text_alignment[]`**: Reconcile every quoted statistic/number verbatim between `/input/` sources and drafted prose (`check_literal_numbers_preserved`).
- **`evidence_quotes[]`**, **`author_review_checklist[]`** & **`contract_fields`**: Ground anchor quotes via `snap_quote_5level`, flag uncertain/conflicting claims for author review, and populate extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/paper_writer_engine.py build \
  --spec /app/work/paper-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
```

Default non-blocking build (`rc=0`); inspect `/app/output/validation.json`, fix any flagged issue, and rebuild until `PASS`.

## Non-Negotiable Evidence-Based Writing Rules

1. **Findable & Verifiable Claims**: Every substantive claim traces to a concrete `/input/` source file and verbatim excerpt (`snap_quote_5level`).
2. **Accurate Bibliographic Identity**: Never cite unverified papers, invent DOIs/metadata, or misattribute a narrower/weaker source finding to support a broader claim.
3. **Calibrated Epistemic Strength**: Never upgrade correlation to causation, single small-sample findings to field consensus, or conceal contradictory evidence.
4. **Reproducible Audit Trail**: Emit editable `manuscript-draft.md`, `citation-claim-audit.csv`, `material-evidence-map.csv`, `consistency-audit.json`, and standalone `verify_paper_draft.py`.

## Deliverables Under `/app/output/`

- `result.json`, `manuscript-draft.md`, `citation-claim-audit.csv`, `material-evidence-map.csv`, `consistency-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_paper_draft.py` (verifies editable draft, 100pct source coverage, and SHA-256 input immutability)

In your final reply, concisely summarize drafted evidence-bound sections, verified claim-to-citation mappings, epistemic strength/conflict calibrations, author-review flags, and `/app/output/` deliverables.
