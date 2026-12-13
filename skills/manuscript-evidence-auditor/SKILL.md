---
name: manuscript-evidence-auditor
description: "Full-text scientific manuscript and evidence review auditor covering six concrete review facets and three structural alignment checks with typed findings, dual-anchor verbatim quote grounding, calibrated severity, substantive-vs-reporting-vs-normative classification, and zero forced or planted defect verdicts."
---

# Scientific Manuscript & Evidence Review Auditor (`manuscript-evidence-auditor` v2.0.0)

Turn full scientific manuscripts into structured, actionable, low-false-positive quality reviews across all 6 mandatory facets — separating substantive flaws, reporting gaps, and journal norms while grounding every finding verbatim in the source text.

## Fast 2-Step Workflow

### Step 1: Inventory Manuscript & Map Section Structure (`init`)

```bash
python3 /skills/weekly-skill/scripts/quality_review_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/sources-inventory.csv`. Inspect section headings, Abstract/Methods/Results/Discussion/Conclusion correspondence, tables/captions, references, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Six-Facet Quality Spec & Build Verified Bundle (`build`)

Update `/app/work/review-spec.starter.json` -> `/app/work/review-spec.json`:
- **`structural_alignment`**: Verify `abstract_vs_body`, `intro_questions_vs_conclusions`, and `methods_vs_results` correspondence.
- **`facet_reviews{}`**: Audit ALL 6 mandatory facets (`factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_integrity`) using honest statuses (`pass_no_defect_found`, `issues_found`, `needs_human_verification`, `not_applicable_in_input`). Never invent planted defects on clean facets!
- **`findings[]`**: Log each real issue with `facet`, `issue_class` (`substantive_method_flaw`, `reporting_completeness_gap`, `factual_or_citation_error`, `logical_or_overclaim_gap`, `publishability_normative`, `advisory_suggestion`, `needs_human_verification`), `severity` (`high`/`medium`/`low`/`info`), `speaker_role` (`manuscript_author` vs `cited_prior_work`), `source_rel`, exact `locator`, verbatim `verbatim_quote` (plus `counter_quote` for cross-section contradictions), `issue_summary`, and actionable `revision_suggestion`.
- **`contract_fields`**: Fill any custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/quality_review_engine.py build \
  --spec /app/work/review-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output
```

Resolve any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Quality-Review Rules

1. **Zero Planted Defects & Low False Positives**: Report clean facets honestly as `pass_no_defect_found`; do not flag disciplinary style norms or intentional scope choices as scientific errors.
2. **Distinguish Method Flaws vs Reporting Gaps vs Publishability Norms**: Classify every finding explicitly in `issue_class`.
3. **Speaker-Role & Dual-Anchor Discipline**: Never blame authors for limitations quoted from `cited_prior_work`; anchor contradictions with both `verbatim_quote` and `counter_quote`.
4. **Honest Offline Scope**: Mark unprovided references/raw files `needs_human_verification` rather than claiming live external checks.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with structural alignment, 6 facet reviews, typed findings, grounded quotes, and scorecard)
- `quality-review-report.md`, `quality-findings.csv`, `facet-scorecard.json`, `operations-log.json`, `validation.json`
- Standalone `verify_quality_review.py` (verifies 6-facet completeness, findings ledger, and input SHA-256 immutability)

In your final reply, concisely present structural alignment, the 6-facet scorecard, prioritized findings grouped by substantive vs reporting vs normative class with locators and revisions, items marked `needs_human_verification`, and `/app/output/` deliverables.

> **Organizer Scope Guard (challenge-398dc732)**: Full scientific text is the ground truth; never invent forced or planted defect verdicts on clean sections.

> **Non-blocking convergence (`v2.0.0`)**: Default `build` emits full deliverables with `rc=0` and logs diagnostics to `validation.json` for targeted one-pass cleanup.
