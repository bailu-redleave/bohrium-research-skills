---
name: academic-bilingual-translator
description: High-fidelity academic translation and bilingual manuscript engine locking discipline terminology across body/captions/footnotes while preserving significant digits, comparison operators, sci-tokens (CO2/PM2.5/IL-6), compound units (mg/kg), citations, cross-reference IDs, and epistemic hedging strength.
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib"
---

# Academic Translation & Bilingual Writing Engine (`v2.0.0`)

> Budget guard: **64 requests / 900 s / 16,384 tokens**. Finish in 2 commands (`init` -> populate `translation-spec.json` -> non-blocking `build`). Detailed rules in [references/domain-rules.md](./references/domain-rules.md).

## Hard Bilingual Red Lines
1. **Locked Terminology Across Every Unit**: Enforce one canonical discipline term in abstract, body, captions, and footnotes; eliminate every `forbidden_variant`.
2. **Exact Numeric, Operator, Sci-Token & Unit Fidelity**: Never round significant digits (`1.50` != `1.5`), alter comparison operators (`<` / `<=` / `>` / `>=`), mutate compound-unit denominators (`mg/kg` != `mg/L`), or drift sci-tokens (`PM2.5`, `CO2`, `IL-6`).
3. **1-to-1 Structure & Cross-References**: Preserve unit order, numeric/author-year citations, and canonical cross-refs (`Fig. 2a` <-> `图 2a`).
4. **Epistemic & Negation Fidelity**: Never escalate hedged claims (`may`/`suggests`/`初步表明`) into definitive proof (`proves`/`确凿证明`) or drop negations.

## Step 1: Segment Source Manuscript into Indexed Units (`init`)

```bash
S=/skills/weekly-skill/scripts/translation_engine.py
python3 "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/translation-spec.starter.json /app/work/translation-spec.json
```

Read `/app/work/corpus-digest.md` and `/app/work/source-units.json`. Inspect translation direction, format contract in `/input/case.json`, discipline glossary, and captions/tables/references.

## Step 2: Populate Spec & Build Non-Blocking Verified Bundle (`build`)

Edit `/app/work/translation-spec.json`: fill `terminology_glossary[]`, translate 100% of `aligned_units[]`, record `translator_notes[]` for ambiguous terms/idioms, and mirror any extra `contract_fields`. Write `/app/work/answer.md`, then run (default non-blocking `rc=0`; fix any error logged in `validation.json` and re-run once):

```bash
python3 "$S" build --spec /app/work/translation-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
python3 /app/output/verify_translation.py /app/output
```

## `/app/output/` Deliverables
`result.json`, `translated-manuscript.md`, `bilingual-aligned.md`, `terminology-table.csv`, `fidelity-audit.json`, `operations-log.json`, `validation.json`, `verify_translation.py`.
