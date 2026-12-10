---
name: study-quality-assessor
description: Evidence-anchored literature study quality appraisal and bias risk grading across 4 mandatory dimensions (study design, evidence sufficiency, bias risk, reporting completeness) with 4-level bias classification (explicitly_present, possibly_present, no_indication, insufficient_evidence), sentence/table-level verbatim quote grounding, deterministic grading thresholds, honest abstention on missing/abstract-only evidence, and human-review adjudication hooks. Use when evaluating methodological quality, bias risk, and source-bound evidence reliability of scientific papers and local Crossref/EuropePMC/reference-graph snapshots.
---

# Study Quality Assessor (`v1.0.1`)

Produce reproducible, sentence/table-anchored study quality appraisal tables ("Dimension -> Judgment -> Verbatim Evidence -> Risk Grade") — replacing generic abstract paraphrases with study-type-matched checklists, 4-level bias classification, deterministic grading thresholds, honest abstention on missing evidence, and human-review adjudication hooks.

## Fast 2-Step Workflow

### Step 1: Inventory Local Papers, Metadata Snapshots & Reference Graph (`init`)

```bash
python3 /skills/weekly-skill/scripts/quality_eval_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Inspect every local scientific document, Crossref/EuropePMC/publisher metadata snapshot, retained reference graph, incremental import state, and `/input/case.json` `output_contract`.

### Step 2: Populate Appraisal Spec & Build Verified Bundle (`build`)

Update `/app/work/appraisal-spec.starter.json` -> `/app/work/appraisal-spec.json`:
- **`search_and_corpus_scope`**: Document the research question, local documents/snapshots covered, organizer-local import state notes, and explicit omissions/limits.
- **`studies[]`**: For each appraised study specify `study_id`, `source_rel`, `study_type` (`rct`, `observational_cohort`, `case_control`, `cross_sectional`, `preclinical_bench`, `computational_benchmark`, `systematic_review`, or `methodological_or_other`), `availability_status` (`full_text_local`, `abstract_or_metadata_only`, `reference_graph_entry`, `unreadable_or_missing`), `quality_assessments[]`, `overall_grade`, and `grade_rationale`.
- **`quality_assessments[]`**: Cover ALL 4 mandatory dimensions (`study_design`, `evidence_sufficiency`, `bias_risk`, `reporting_completeness`), assign a strict 4-level `bias_level` (`explicitly_present`, `possibly_present`, `no_indication`, `insufficient_evidence`), and attach exact sentence/table `locator` + `verbatim_quote` from `/input/` for every non-abstained item.
- **Deterministic Overall Grade**: Match `overall_grade` strictly to the threshold rules (`>=50pct` or `>=2` `insufficient_evidence` -> `abstained_insufficient_evidence`; `>=2` `explicitly_present` -> `critical_or_ungradable`; `1` `explicitly_present` or `>=2` `possibly_present` -> `low`; `1` `possibly_present` or `1` `insufficient_evidence` -> `moderate`; all `no_indication` with full text -> `high`).
- **`human_review_hooks[]`**: Record adjudication triggers, reviewer disagreement/override slots, decision rules, and rubric-refinement feedback actions.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/quality_eval_engine.py build \
  --spec /app/work/appraisal-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Appraisal Discipline

1. **Zero Abstract-Paraphrase Fluff**: Every non-abstained judgment must quote an exact verifiable sentence/table snippet from `/input/` with page/section/table locator.
2. **Honest Abstention Over Guessing**: Abstract-only or unreadable sources CANNOT be assigned `no_indication` on full-text bias or reporting items; abstain explicitly with `insufficient_evidence`.
3. **Explainable Threshold Closure**: Every study's `overall_grade` must mathematically follow the documented domain-level thresholds and carry an explicit `grade_rationale`.
4. **Source-Bound Honesty**: Never claim live remote Crossref/EuropePMC coverage, global novelty/latest-publication completeness, fabricated full text/citations, or formal peer review / clinical decision authority.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with 4-dimension study appraisals, verified deterministic grades, bias distribution, human-review hooks, and scorecard)
- `quality-appraisal-report.md`, `quality-appraisal-table.csv`, `bias-grading-summary.json`, `operations-log.json`, `validation.json`
- Standalone `verify_study_quality.py` (re-checks 4-dimension coverage, 4-level bias enum, threshold grade closure, and SHA-256 input immutability)

In your final reply, concisely present the local corpus scope, study-by-study 4-dimension appraisal matrix with sentence/table evidence anchors, deterministic overall grades & thresholds, abstentions/missing evidence, human-review adjudication hooks, and `/app/output/` deliverables.
