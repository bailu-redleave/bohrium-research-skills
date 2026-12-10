---
name: methods-stats-reviewer
description: Rigorous scientific methodology and statistical analysis review over full manuscripts — auditing experimental design, randomization/blinding/controls, sample size and statistical power, test assumptions, multiple-testing correction, effect sizes/confidence intervals, and data-analysis reproducibility. Distinguishes substantive methodological flaws from reporting gaps, preserves speaker-role attribution, never forces planted defect verdicts on clean facets, anchors findings verbatim via 5-level quote snapping, and delivers actionable statistical revisions. Use when reviewing research methods and statistics.
---

# Research Methods & Statistics Reviewer (`v1.0.0`)

Audit full scientific manuscripts specifically for methodological rigor and statistical validity — inspecting design validity, controls, sample size/power, distributional assumptions, multiple-testing control, and reporting transparency while keeping false positives near zero and never fabricating planted defect verdicts on sound sections.

## Fast 2-Step Workflow

### Step 1: Inventory Full Manuscript, Tables & Statistical Sections (`init`)

```bash
python3 /skills/weekly-skill/scripts/quality_review_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/sources-inventory.csv`. Inspect Methods, Results, statistical tables, error bars/CI/p-value reporting, sample sizes, control definitions, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Methods & Statistics Review Spec and Build Bundle (`build`)

Update `/app/work/review-spec.starter.json` -> `/app/work/review-spec.json`:
- **`structural_alignment`**: Verify `abstract_vs_body`, `intro_questions_vs_conclusions`, and `methods_vs_results` statistical consistency (do reported tests in Results actually match the Methods plan?).
- **`facet_reviews{}`**: Evaluate all 6 review facets (`method_design`, `statistical_reporting`, `factual_verification`, `citation_support`, `argument_chain`, `academic_integrity`) honestly (`pass_no_defect_found`, `issues_found`, `needs_human_verification`, `not_applicable_in_input`). Never force defect verdicts on clean facets!
- **`findings[]`**: Log each verified methodological or statistical issue with `facet`, `issue_class` (`substantive_method_flaw`, `reporting_completeness_gap`, `factual_or_citation_error`, `logical_or_overclaim_gap`, `publishability_normative`, `advisory_suggestion`, `needs_human_verification`), `severity`, `speaker_role` (`manuscript_author` vs `cited_prior_work`), `source_rel`, exact `locator`, verbatim `verbatim_quote` (+ `counter_quote` for Methods-vs-Results contradictions), `issue_summary`, and concrete `revision_suggestion` (e.g., exact alternative test, multiplicity correction, or missing parameter to report).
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

## Non-Negotiable Methods & Statistics Review Rules

1. **Zero Forced / Planted Defects**: Mark clean methodological or statistical facets honestly as `pass_no_defect_found`.
2. **Separate Substantive Flaws from Reporting Gaps**: Clearly distinguish invalid statistical inference (e.g., pseudoreplication, data leakage, uncorrected multiplicity) from missing reporting details (e.g., unstated exact p-value or software version).
3. **Speaker-Role & Dual-Anchor Precision**: Never attribute limitations of `cited_prior_work` to the manuscript authors; ground contradictions with both `verbatim_quote` and `counter_quote`.
4. **Offline Honesty**: Mark checks requiring unavailable raw datasets or code `needs_human_verification` without claiming live execution.

## Deliverables Under `/app/output/`

- `result.json`, `quality-review-report.md`, `quality-findings.csv`, `facet-scorecard.json`, `operations-log.json`, `validation.json`, and standalone `verify_quality_review.py`

In your final reply, concisely summarize Methods-vs-Results alignment, prioritized methodological and statistical findings with locators and concrete fixes, clean facets passed without defect, items requiring raw data/code verification, and `/app/output/` deliverables.
