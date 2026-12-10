---
name: academic-writing-integrator
description: "Source-grounded academic writing engine transforming fixed research materials (tables, figures, notes, code outputs, references) into complete editable scientific manuscripts with 100pct material provenance indexing, tri-directional verbatim numeric alignment, citation-to-claim verification, explicit missing-material flags, and anti-causal-overclaim guardrails."
---

# Academic Writing Integrator (`academic-writing-integrator` v1.0.0)

Turn raw research materials (experimental tables, lab notes, figures/captions, code outputs, and local references) into a directly editable, review-ready scientific manuscript — preserving every scalar number, unit, sample size, error bar, significance value, and citation verbatim while flagging missing captions, metric conflicts, or unverified references explicitly.

## Fast 2-Step Workflow

### Step 1: Inventory Research Materials, Numbers & Citations (`init`)

```bash
python3 /skills/weekly-skill/scripts/paper_writer_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/materials-inventory.csv`. Inspect every experimental table, lab note, figure asset/caption, code log, reference source, extracted numeric tokens, and `/input/case.json` `output_contract`.

### Step 2: Populate Manuscript Spec & Build Verified Bundle (`build`)

Update `/app/work/paper-spec.starter.json` -> `/app/work/paper-spec.json`:
- **`material_index[]`**: Account for 100pct of `/input/` files with `role` (`experiment_data`, `figure_asset`, `figure_caption`, `code_output`, `lab_note`, `reference_source`, `manuscript_outline`, `unreadable_quarantined`) and `target_sections[]`.
- **`manuscript_sections`**: Provide full editable prose for all 9 sections (`abstract`, `introduction`, `methods`, `results`, `discussion`, `limitations`, `conclusions`, `references`, `data_availability`) — use explicit `[MISSING_MATERIAL_FLAG: ...]` wherever source material is absent rather than inventing data.
- **`figure_table_text_alignment[]`**: Verify tri-directional alignment (`source_rel`, `source_value_verbatim`, `manuscript_value_verbatim`, `status`: `aligned` / `conflict_flagged` / `missing_caption_or_data`); engine enforces verbatim numeric preservation (`check_literal_numbers_preserved`) against both `/input/` and `manuscript-draft.md`.
- **`citation_claim_map[]`**: Bind every citation key to its supported claim, section, `source_rel`, `doi_or_id`, `verification_status` (`verified_in_input`, `missing_from_input_flagged`, `mismatch_flagged`), and `verbatim_quote`.
- **`evidence_quotes[]`**, **`author_review_checklist[]`** & **`contract_fields`**: Ground key quotes via `snap_quote_5level`, list items requiring author confirmation, and populate extra keys required by `/input/case.json`.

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
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Material-Grounded Writing Rules

1. **Real Editable Manuscript, Never Outlines**: Emit complete editable Markdown sections (`manuscript-draft.md`) ready for direct author editing.
2. **Verbatim Numeric & Unit Fidelity**: Never silently round, convert units, drop error bars/sample sizes, or invent unperformed experiments.
3. **Strict Citation-Claim Binding**: Cite only sources verified in `/input/`, or flag missing bibliographic records explicitly; never invent DOIs or claim live database lookups.
4. **Epistemic Caution**: Do not upgrade correlational or observational trends into definitive causal claims.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with material index, tri-directional alignment, citation audit, author checklist, and scorecard)
- `manuscript-draft.md`, `material-evidence-map.csv`, `citation-claim-audit.csv`, `consistency-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_paper_draft.py` (verifies editable draft, 100pct material coverage, and input SHA-256 immutability)

In your final reply, concisely summarize drafted manuscript sections, tri-directional numeric alignment checks, audited citations, explicit missing-material / author-review flags, and `/app/output/` deliverables.

> **Organizer Scope Guard (challenge-a2c6f23b)**: Actual input files and source papers are the sole factual ground truth; never fabricate missing experiments or live citations.
