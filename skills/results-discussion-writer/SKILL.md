---
name: results-discussion-writer
description: Source-grounded scientific Results and Discussion section drafting engine enforcing strict separation of observed data reporting (verbatim numbers, units, error bars, exact p-values, sample sizes, null/negative findings) from calibrated Discussion interpretation (mechanistic framing, literature comparison, explicit limitations, non-causal boundaries), tri-directional figure/table/prose numeric consistency, and reproducible evidence ledgers. Use when drafting or revising Results and Discussion sections from fixed research materials.
---

# Results & Discussion Section Writer (`v1.0.0`)

Draft publication-grade, directly editable Results and Discussion sections from fixed experimental tables, figures, statistics, and local literature — keeping observed metrics strictly verbatim in Results, calibrating mechanistic interpretations and literature comparisons honestly in Discussion, preserving null/conflicting results, and preventing causal overreach or invented experiments.

## Fast 2-Step Workflow

### Step 1: Inventory Experimental Results, Tables, Figures & References (`init`)

```bash
python3 /skills/weekly-skill/scripts/paper_writer_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/materials-inventory.csv`. Inspect every experimental table, statistical output, figure caption, negative/null finding, local comparison paper, and `/input/case.json` `output_contract`.

### Step 2: Populate Results/Discussion Spec & Build Verified Bundle (`build`)

Update `/app/work/paper-spec.starter.json` -> `/app/work/paper-spec.json`:
- **`material_index[]`**: Account for 100pct of `/input/` materials (`experiment_data`, `figure_asset`, `figure_caption`, `code_output`, `reference_source`, `unreadable_quarantined`) mapped to `results`, `discussion`, and `limitations`.
- **`manuscript_sections`**: Provide complete editable prose with crisp functional boundaries:
  - **`results`**: Report observed trends, exact scalar values, units, SD/SE/95% CIs, sample sizes, test statistics, exact p-values, figure/table pointers, and null/negative outcomes with zero speculative extrapolation.
  - **`discussion`**: Interpret patterns in light of Methods and cited `/input/` literature, explicitly separate supported findings from hypotheses, compare agreements and discrepancies with prior work, and avoid upgrading correlations to causal proof.
  - **`limitations`** & **`conclusions`** (plus companion sections as requested by `/input/case.json`): Explicitly state sample/methodological boundaries and mark absent materials with `[MISSING_MATERIAL_FLAG: ...]`.
- **`figure_table_text_alignment[]`**: Verify verbatim numeric alignment (`check_literal_numbers_preserved`) across source tables, figure captions, and drafted Results/Discussion prose.
- **`citation_claim_map[]`**, **`evidence_quotes[]`**, **`author_review_checklist[]`** & **`contract_fields`**: Bind every Discussion comparison citation to `/input/` sources (`snap_quote_5level`), flag unresolved discrepancies for author review, and populate extra `/input/case.json` keys.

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

Resolve any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Results & Discussion Discipline

1. **Strict Results vs Discussion Separation**: Keep raw measurements/statistics objective in Results; place interpretation, literature synthesis, and boundary caveats in Discussion and Limitations.
2. **100% Numeric & Null-Result Fidelity**: Preserve every scalar, unit, dispersion metric, sample size, and non-significant/negative result verbatim without cherry-picking.
3. **Grounded Literature Comparison**: Cite only verified `/input/` literature when comparing agreements or conflicts; never invent citations or claim live searches.
4. **Calibrated Claims**: Never turn observational/correlational associations or limited experiments into broad causal generalizations.

## Deliverables Under `/app/output/`

- `result.json`, `manuscript-draft.md`, `material-evidence-map.csv`, `citation-claim-audit.csv`, `consistency-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_paper_draft.py` (verifies editable draft, 100pct source coverage, and SHA-256 input immutability)

In your final reply, concisely summarize drafted Results and Discussion prose, verbatim table/figure/text numeric alignment, literature comparisons and limitations, author-review flags, and `/app/output/` deliverables.
