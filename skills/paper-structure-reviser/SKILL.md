---
name: paper-structure-reviser
description: Six-dimension source-grounded scientific paper structure diagnosis and actionable editing-plan engine — checking Abstract-vs-Body, Introduction-questions-vs-Conclusions, and Methods-vs-Results alignment, auditing section logic, paragraph transitions, information placement, and redundancy across full scientific text with dual-anchor verbatim quotes, calibrated severity, zero predetermined/planted defects, and clean editable JSON/Markdown revision plans without unsolicited full rewrites.
---

# Scientific Paper Structure Diagnoser & Reviser (`v1.0.0`)

Diagnose structural, logical, and section-alignment issues across full scientific manuscripts and produce a crisp, source-grounded six-dimension editing plan (`JSON` + `Markdown`) — anchoring every recommendation to verbatim manuscript quotes and locators, reporting clean dimensions honestly without planted defects, and avoiding unsolicited full rewrites or optional heavy binaries unless requested.

## Fast 2-Step Workflow

### Step 1: Inventory Manuscript & Map Section Architecture (`init`)

```bash
python3 /skills/weekly-skill/scripts/quality_review_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/sources-inventory.csv`. Map the full section hierarchy (Title, Abstract, Introduction, Methods, Results, Discussion, Limitations, Conclusions, Tables/Figures, References) and inspect `/input/case.json` `output_contract`.

### Step 2: Populate Six-Dimension Editing Plan Spec & Build Verified Bundle (`build`)

Update `/app/work/review-spec.starter.json` -> `/app/work/review-spec.json`:
- **`structural_alignment`**: Evaluate `abstract_vs_body`, `intro_questions_vs_conclusions`, and `methods_vs_results` correspondence across the full scientific text.
- **`facet_reviews{}`**: Audit ALL 6 concrete dimensions (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_integrity` — mapping section-level structural coherence, argument flow, placement of methods/results/discussion content, cross-section consistency, and scope alignment) using honest statuses (`pass_no_defect_found`, `issues_found`, `needs_human_verification`, `not_applicable_in_input`). Never assume predetermined or planted defects!
- **`findings[]`**: Record concrete structural/revision actions with `facet`, `issue_class` (`substantive_method_flaw`, `reporting_completeness_gap`, `factual_or_citation_error`, `logical_or_overclaim_gap`, `publishability_normative`, `advisory_suggestion`, `needs_human_verification`), `severity` (`high`/`medium`/`low`/`info`), `speaker_role` (`manuscript_author` vs `cited_prior_work`), `source_rel`, exact `locator`, verbatim `verbatim_quote` (plus `counter_quote` for cross-section structural mismatches), `issue_summary`, and concrete `revision_suggestion` (move/split/merge/tighten instructions).
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/quality_review_engine.py build \
  --spec /app/work/review-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Structural Diagnosis Rules

1. **Six-Dimension Source-Grounded Editing Plan**: Deliver actionable, prioritized structural edits grounded verbatim in the actual scientific text rather than vague prose impressions or unsolicited full rewrites.
2. **No Predetermined or Planted Defects**: Report well-structured dimensions honestly as `pass_no_defect_found`; distinguish structural/logical gaps from minor stylistic preferences.
3. **Cross-Section Dual-Anchor Grounding**: Anchor structural misalignments (e.g., Abstract promise vs Results evidence, Results interpretation leakage, Intro research question vs Conclusion) with both `verbatim_quote` and `counter_quote`.
4. **Editable JSON/Markdown Deliverables**: Prioritize crisp, reproducible editable `result.json`, `quality-review-report.md`, and `quality-findings.csv` without fabricating scientific data or external approvals.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with structural alignment, 6-dimension review scorecard, prioritized editing plan, and grounded quotes)
- `quality-review-report.md`, `quality-findings.csv`, `facet-scorecard.json`, `operations-log.json`, `validation.json`
- Standalone `verify_quality_review.py` (verifies 6-dimension completeness, findings ledger, and input SHA-256 immutability)

In your final reply, concisely present cross-section alignment diagnostics, the 6-dimension scorecard, prioritized structural revision actions with exact locators, clean/verified dimensions, and `/app/output/` deliverables.
