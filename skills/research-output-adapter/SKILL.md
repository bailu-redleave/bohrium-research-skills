---
name: research-output-adapter
description: Evidence-preserving research output adaptation engine for translating technical papers and reports into audience-matched genres (popular science, policy briefs, press releases, grant summaries, technical/executive briefs). Enforces explicit retention triage (must_keep vs compressible vs removable_jargon), acronym first-mention expansion, locked terminology, verbatim numeric fidelity, causal/caveat strength bounds, length limits, and paragraph-level change tracking. Use when adapting scientific outputs for non-specialist or cross-genre readers.
---

# Research Output Adapter (`v1.0.0`)

Adapt technical scientific papers into clear, ready-to-publish outputs for specific target audiences and genres (`popular_science`, `policy_brief`, `press_release`, `grant_summary`, `technical_brief`, `executive_summary`, `plain_language_summary`) — trimming jargon rather than evidence, expanding acronyms on first mention, preserving numbers and limitations verbatim, and logging every cut or simplification for author review.

## Fast 2-Step Workflow

### Step 1: Inventory Source Manuscript, Acronyms & Audience Constraints (`init`)

```bash
python3 /skills/weekly-skill/scripts/adapter_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Inspect target reader, target genre, word/character limits, key numbers/caveats, domain acronyms, and `/input/case.json` `output_contract`.

### Step 2: Populate Adaptation Spec & Build Verified Bundle (`build`)

Update `/app/work/adaptation-spec.starter.json` -> `/app/work/adaptation-spec.json`:
- **`audience_profile`**: Specify `target_audience`, `target_genre`, `max_words`/`max_chars` (0 if uncapped), and `register_notes`.
- **`retention_triage[]`**: Classify source elements into `must_keep` (with `required_marker` checked verbatim against `adapted-output.md`), `compressible`, and `removable_jargon`.
- **`glossary_and_acronyms[]`**: For every retained acronym, specify `plain_explanation` (must appear in `adapted-output.md`) and any `forbidden_variants[]`.
- **`fact_anchors[]`**: Bind key adapted claims (`adapted_claim`) to verbatim `/input/` quotes (`source_rel`, `source_quote`); engine verifies `snap_quote_5level` AND verbatim numeric preservation (`check_literal_numbers_preserved`).
- **`adapted_markdown`**: Provide the full, directly editable adapted draft emitted to `/app/output/adapted-output.md`.
- **`adaptation_change_log[]`**, **`author_confirmations_required[]`** & **`contract_fields`**: Record paragraph-level simplification justifications, flag confidential/unpublished constraints, and populate custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/adapter_engine.py build \
  --spec /app/work/adaptation-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Adaptation Discipline

1. **Trim Jargon, Never Evidence**: Every `must_keep` finding, number, sample size, and limitation must survive into `adapted-output.md`.
2. **Explain Acronyms & Lock Terms**: Expand every retained acronym on first mention and keep one consistent term per concept.
3. **Preserve Claim Strength**: Never sensationalize preliminary/correlational findings into miracle cures, guaranteed outcomes, or definitive causation.
4. **Reversible & Auditable**: Deliver editable `adapted-output.md` plus `adaptation-change-log.csv` so the original author can verify every simplification.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with audience profile, triage ledger, grounded facts, change log, and scorecard)
- `adapted-output.md`, `adaptation-change-log.csv`, `adaptation-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_adaptation.py` (verifies adapted draft, change log, and input SHA-256 immutability)

In your final reply, concisely summarize audience/genre strategy, retained evidence & caveats, expanded acronyms, key simplification decisions, and `/app/output/` deliverables.
