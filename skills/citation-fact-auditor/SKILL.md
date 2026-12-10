---
name: citation-fact-auditor
description: Source-bound scientific citation-support and factual-claim auditing across 6 mandatory review facets (factual verification, citation support, method design, statistical reporting, argument chain, academic integrity) — separating citation existence from semantic support (fully/partially/unsupported/indeterminate), preserving speaker-role attribution, never forcing planted defects on clean facets, grounding verbatim quotes losslessly, and outputting actionable revision guidance. Use when auditing research papers for citation accuracy, numeric consistency, and factual rigor.
---

# Citation & Fact Auditor (`v1.0.0`)

Audit research manuscripts and reference sources across all 6 review facets with strict speaker-role separation, 4-state citation-support adjudication, lossless verbatim quote grounding, and zero fabricated or planted defect verdicts.

## Fast 2-Step Workflow

### Step 1: Inventory Manuscript & Reference Sources (`init`)

```bash
python3 /skills/weekly-skill/scripts/fact_audit_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/sources-inventory.csv`. Inspect the full manuscript text, reference/citation sources, tables/captions, and exact `output_contract` fields in `/input/case.json`.

### Step 2: Populate Six-Facet Audit Spec & Build Verified Bundle (`build`)

Update `/app/work/audit-spec.starter.json` -> `/app/work/audit-spec.json`:
- **`facet_reviews{}`**: Explicitly audit ALL 6 mandatory facets (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_integrity`) using honest statuses (`pass_no_defect_found`, `issues_found`, `needs_human_verification`, `not_applicable_in_input`). Never invent a defect just to populate a clean facet!
- **`citation_checks[]`**: Adjudicate each audited citation-claim pair with `support_verdict` (`fully_supported`, `partially_supported`, `unsupported`, or `indeterminate`), `citation_exists_in_input`, `source_reliability_note` (preprint vs journal/retraction note), `claim_locator`, verbatim `manuscript_quote`/`reference_quote` grounded in `/input/`, and factual `rationale`.
- **`findings[]`**: Classify every genuine finding with `facet`, `finding_type` (`factual_error`, `insufficient_evidence`, `normative_issue`, `advisory_suggestion`, `needs_human_verification`), `severity` (`high`, `medium`, `low`, `info`), `speaker_role` (`manuscript_author`, `cited_prior_work`, `table_or_figure_caption`, `supplementary_material`), `source_rel`, exact `locator`, verbatim `verbatim_quote`, `issue_summary`, and actionable `revision_suggestion`.
- **`contract_fields`**: Fill any custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/fact_audit_engine.py build \
  --spec /app/work/audit-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Citation & Fact-Check Discipline

1. **Citation Existence != Claim Support**: Explicitly distinguish whether a cited paper exists from whether its actual text supports the manuscript's claim scope.
2. **Honest Six-Facet Statuses (Zero Planted Defects)**: Report `pass_no_defect_found` whenever a facet is verified clean and `indeterminate` / `needs_human_verification` whenever cited source text is absent from `/input/`.
3. **Speaker-Role Attribution**: Never attribute a limitation quoted from prior work (`cited_prior_work`) as an author claim error (`manuscript_author`).
4. **Verbatim Grounding & Actionable Revisions**: Anchor every finding and citation check to exact page/section/paragraph/table locators and verbatim `/input/` quotes, paired with concrete sentence-level revisions.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with 6 facet reviews, 4-state citation checks, typed findings, grounded quotes, and scorecard)
- `audit-report.md`, `citation-support-matrix.csv`, `findings-ledger.csv`, `facet-summary.json`, `operations-log.json`, `validation.json`
- Standalone `verify_citation_audit.py` (verifies 6-facet completeness, matrices, and input SHA-256 immutability)

In your final reply, concisely present the 6-facet review summary, 4-state citation-support verdicts, typed findings with locators/severities/revisions, items marked `indeterminate`/`needs_human_verification`, and `/app/output/` deliverables.
