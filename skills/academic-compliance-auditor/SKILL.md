---
name: academic-compliance-auditor
description: Source-grounded academic integrity, research ethics, and publishing-compliance auditor over full scientific manuscripts — checking IRB/IACUC ethics approvals, informed consent, conflict-of-interest and funding disclosures, data and code availability, authorship/attribution transparency, citation integrity, and reporting-guideline adherence. Distinguishes missing disclosures from substantive integrity red flags, preserves speaker-role attribution, never forces planted misconduct verdicts on clean manuscripts, and grounds every finding verbatim via 5-level quote snapping. Use when conducting academic compliance and ethics checks.
---

# Academic Norms & Compliance Auditor (`v1.0.0`)

Conduct objective, low-false-positive academic norms, research ethics, and publication-compliance audits over full scientific manuscripts — verifying ethics/consent disclosures, COI/funding statements, data/code availability, citation integrity, and reporting norms without fabricating planted misconduct accusations or claiming live external plagiarism/registry checks.

## Fast 2-Step Workflow

### Step 1: Inventory Full Manuscript, Disclosures & Compliance Sections (`init`)

```bash
python3 /skills/weekly-skill/scripts/quality_review_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/sources-inventory.csv`. Inspect Ethics/IRB/IACUC statements, Informed Consent, Funding, Conflict of Interest (COI), Data/Code Availability, Author Contributions, Acknowledgements, citation attribution, and `/input/case.json` `output_contract`.

### Step 2: Populate Compliance Audit Spec and Build Verified Bundle (`build`)

Update `/app/work/review-spec.starter.json` -> `/app/work/review-spec.json`:
- **`structural_alignment`**: Verify `abstract_vs_body`, `intro_questions_vs_conclusions`, and `methods_vs_results` disclosure consistency (e.g., human/animal subjects in Methods matched by ethics approval statement).
- **`facet_reviews{}`**: Audit all 6 review facets (`academic_integrity`, `citation_support`, `factual_verification`, `method_design`, `statistical_reporting`, `argument_chain`) with honest verdicts (`pass_no_defect_found`, `issues_found`, `needs_human_verification`, `not_applicable_in_input`). Never invent misconduct verdicts on clean facets!
- **`findings[]`**: Record each verified compliance gap or red flag with `facet`, `issue_class` (`publishability_normative`, `reporting_completeness_gap`, `factual_or_citation_error`, `substantive_method_flaw`, `logical_or_overclaim_gap`, `advisory_suggestion`, `needs_human_verification`), `severity`, `speaker_role` (`manuscript_author` vs `cited_prior_work`), `source_rel`, exact `locator`, verbatim `verbatim_quote` (+ `counter_quote` if disclosures contradict), `issue_summary`, and actionable `revision_suggestion`.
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

## Non-Negotiable Compliance Audit Rules

1. **Zero Planted Misconduct Verdicts**: Mark compliant facets honestly as `pass_no_defect_found` and non-applicable checks (e.g., IACUC for pure computational work) as `not_applicable_in_input`.
2. **Missing Disclosure != Proven Misconduct**: Separate missing/incomplete compliance disclosures (`reporting_completeness_gap` / `publishability_normative`) from verifiable factual or attribution contradictions.
3. **Speaker-Role & Verbatim Grounding**: Anchor every finding to exact manuscript text; never misattribute statements from `cited_prior_work` to the authors.
4. **Offline Scope Honesty**: Mark external registry, plagiarism database, or image-forensic checks unavailable offline as `needs_human_verification`.

## Deliverables Under `/app/output/`

- `result.json`, `quality-review-report.md`, `quality-findings.csv`, `facet-scorecard.json`, `operations-log.json`, `validation.json`, and standalone `verify_quality_review.py`

In your final reply, concisely summarize compliance scorecard across ethics/COI/funding/data-code/citations, actionable disclosure fixes vs clean passed facets, items requiring human/external verification, and `/app/output/` deliverables.
