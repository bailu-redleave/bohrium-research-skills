---
name: academic-bilingual-translator
description: High-fidelity academic translation and bilingual manuscript writing engine enforcing locked discipline terminology across body/captions/footnotes, verbatim significant-digit and comparison-operator fidelity, chemical/biological sci-token and compound-unit denominator preservation, canonical cross-reference ID and citation integrity, cross-lingual epistemic hedge preservation, and 1-to-1 unit-aligned editable deliverables. Use when translating scientific manuscripts (EN<->ZH or multilingual) or authoring parallel bilingual drafts.
---

# Academic Translation & Bilingual Writing Fidelity Engine (`v1.0.0`)

Produce directly editable translated manuscripts and side-by-side bilingual alignments — locking discipline terminology across every section and caption while deterministically guarding significant digits, comparison operators, `sci_tokens` (`CO2`/`PM2.5`/`IL-6`), compound units (`mg/kg`), citations, cross-reference IDs, and epistemic hedging strength.

## Fast 2-Step Workflow

### Step 1: Segment Source Manuscript into Indexed Units (`init`)

```bash
python3 /skills/weekly-skill/scripts/translation_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/source-units.json`. Inspect target language direction, required output format (clean translation, bilingual aligned, or annotated), discipline terminology, formulas/tables/captions/references, and `/input/case.json` `output_contract`.

### Step 2: Populate Translation Spec & Build Verified Bundle (`build`)

Update `/app/work/translation-spec.starter.json` -> `/app/work/translation-spec.json`:
- **`terminology_glossary[]`**: Lock every key discipline term (`source_term`, `locked_translation`, `abbreviation`, `forbidden_variants[]`, `discipline_note`) so no inconsistent variant appears across abstract, body, captions, or footnotes.
- **`aligned_units[]`**: Translate 100pct of units from `source-units.json` (`unit_id`, `source_rel`, `unit_type`, `source_text`, `translated_text`, `notes`). Keep significant digits (`1.50` != `1.5`), comparison operators (`<`, `<=`, `>`, `>=`), `sci_tokens` (`PM2.5`, `CO2`, `IL-6`), compound units (`mg/kg`), numeric citations (`[1]`), canonical cross-references (`Fig. 2a` <-> `图 2a`), and hedge/negation strength intact.
- **`translator_notes[]`** & **`contract_fields`**: Document domain-idiom choices, unit conventions, and ambiguous source clauses for author review, and populate extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/translation_engine.py build \
  --spec /app/work/translation-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Bilingual Fidelity Rules

1. **Terminology Consistency**: Use one locked discipline translation throughout abstract, body, captions, and footnotes; eliminate all `forbidden_variants`.
2. **Exact Numeric, Operator, Sci-Token & Unit Fidelity**: Never silently round significant digits (`1.50 -> 1.5`), alter comparison operators (`< 0.05` -> `= 0.05`), mutate compound-unit denominators (`mg/kg -> mg/L`), or drift `PM2.5` -> `PM10`.
3. **Structure & Cross-Reference Integrity**: Preserve 1-to-1 unit order, citations (`[1]`, author-year), and canonical cross-ref IDs (`ref:fig:2a` allows `Fig. 2a` <-> `图 2a` while blocking `2a` -> `2b`).
4. **Epistemic & Negation Boundaries**: Never escalate hedged claims (`may`/`suggests`/`初步表明`) into definitive proof (`proves`/`确凿证明`) or invert negation scope.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with locked glossary, 1-to-1 aligned units, translator notes, and fidelity scorecard)
- `translated-manuscript.md`, `bilingual-aligned.md`, `terminology-table.csv`, `fidelity-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_translation.py` (verifies deliverables, zero fidelity audit errors, and input SHA-256 immutability)

In your final reply, concisely summarize translation direction, locked terminology table, numeric/operator/unit/cross-reference fidelity audit results, translator notes for author review, and `/app/output/` deliverables.
