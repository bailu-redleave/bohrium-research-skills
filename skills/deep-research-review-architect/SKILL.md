---
name: deep-research-review-architect
description: "Multi-source deep research and literature review synthesis architect for concrete domain research questions across 9 attributed sources/10 records — enforcing exact cell-to-document verbatim quotes, 6-axis comparability gating prior to pooling, prospective screening/search protocols, conflict attribution, and strict non-claim of global completeness, novelty, or completed experiments."
---

# Deep Research & Literature Review Architect (`deep-research-review-architect` v1.0.0)

Align multiple scientific papers onto one common-field matrix with exact `source_document_id` + `paragraph_id` provenance, run a 6-axis comparability gate before any quantitative synthesis, keep unreported/noncomparable conditions explicit, and attribute cross-paper conflicts cleanly.

## Fast 2-Step Workflow

### Step 1: Read Workorder & Index Corpus Paragraphs (`init`)

```bash
python3 /skills/weekly-skill/scripts/synth_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/corpus-inventory.csv`. Inspect `/input/comparison-workorder.json` (if present), every supplied corpus document and paragraph ID (`P01..Pk`), target comparison fields, units/conditions, and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate Comparison Spec & Build Verified Bundle (`build`)

Update `/app/work/comparison-spec.starter.json` -> `/app/work/comparison-spec.json`:
- **`common_field_definitions[]`**: Pin shared definitions across all compared papers (object, dataset, method, condition, metric, unit, main conclusion, limitations).
- **`comparability_assessment{}`**: Explicitly test ALL 6 required axes (`task`, `metric`, `units`, `material`, `pollutant`, `budget`) with `status` (`directly_comparable`, `comparable_within_subset`, `noncomparable_do_not_pool`, or `unreported_in_corpus`), `rationale`, and `noncomparable_doc_ids[]`.
- **`comparison_matrix[]`**: Populate aligned cells across `>= 2` distinct `source_document_id`s (never a single-paper summary!) with exact `source_document_id`, `paragraph_id`, `field_name`, `value` (use `"not_reported"` when absent — never fabricate!), `unit_and_metric_context`, and verbatim `verbatim_quote` grounded in that exact document.
- **`quantitative_syntheses[]`**: Only pool documents verified comparable on the relevant axes — NEVER pool unlike datasets, substrates, or dyes flagged `noncomparable_do_not_pool`.
- **`cross_document_findings[]`** & **`contract_fields`**: Classify consistency (`consistent`, `partially_consistent`, `conflicting`, `unreported_in_subset`), attribute every conflict to concrete condition differences (`condition_difference_attribution`), and fill custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/synth_engine.py build \
  --spec /app/work/comparison-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Resolve any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Multi-Document Synthesis Rules

1. **Exact Cell-to-Document Attribution**: Every cell quote is verified against its own annotated `source_document_id` so values never bleed across papers.
2. **Test 6-Axis Comparability Before Pooling**: Explicitly assess `task`, `metric`, `units`, `material`, `pollutant`, and `budget`; never pool noncomparable datasets or dyes.
3. **Retain Noncomparable & Unreported Conditions**: Record `"not_reported"` honestly rather than interpolating missing values.
4. **Attribute Conflicts to Conditions**: Explain disagreements via concrete sample, method, substrate/dye, metric, or budget differences.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with aligned matrix, 6-axis comparability gate, safe subset syntheses, conflict attribution, and scorecard)
- `synthesis-report.md`, `comparison-matrix.csv`, `cross-doc-findings.csv`, `comparability-gate.json`, `operations-log.json`, `validation.json`
- Standalone `verify_comparison.py` (verifies multi-doc coverage, 6-axis comparability gate, and input SHA-256 immutability)

In your final reply, concisely present the common-field comparison table, 6-axis comparability gate verdict (comparable subsets vs noncomparable exclusions), conflict attributions, unreported caveats, and `/app/output/` deliverables.

> **Organizer Scope Guard (challenge-27d794ce)**: Bounded finite-corpus synthesis only: never claim global completeness/novelty or completed unperformed experiments.
