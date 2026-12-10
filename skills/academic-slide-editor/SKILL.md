---
name: academic-slide-editor
description: Academic presentation generation and localized iterative editing engine supporting `edit_existing` (preserving untouched slides and master themes intact) and `from_template` modes via python-pptx (with pure-stdlib OpenXML fallback), slide-by-slide diff ledgers (`slide-diff-ledger.json`), audience/time/slide-count compliance, verbatim numeric and source-anchor grounding (`snap_quote_5level`), real aspect-ratio-locked figure insertion, headless LibreOffice PDF/PNG previews, and standalone `verify_pptx_deck.py`.
---

# Academic Presentation Generator & Localized Editor (`v1.0.0`)

Generate or iteratively edit editable academic `.pptx` slide decks while protecting untouched slides, master layouts, and footers from collateral corruption — recording every localized slide edit in `slide-diff-ledger.json`, grounding all numbers and claims verbatim in `/input/`, enforcing concise slide readability, and inspecting rendered PDF/PNG previews.

## Fast 2-Step Workflow

### Step 1: Inventory Starting Deck, Template Layouts, Paper & Figures (`init`)

```bash
python3 /skills/weekly-skill/scripts/ppt_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/pptx-inventory.json`. Inspect every existing slide (titles, body text, shapes, notes) in the starting `.pptx` deck, master layouts, source papers/tables/figures, and `/input/case.json` fixed audience/time/slide-count/edit instructions.

### Step 2: Populate Generation or Localized-Edit Spec & Build Verified `.pptx` (`build`)

Update `/app/work/deck-spec.starter.json` -> `/app/work/deck-spec.json`:
- **Mode Selection**:
  - Use **`mode: "edit_existing"`** with **`starting_deck_rel`** when revising an existing starting `.pptx` deck — ONLY slides listed in `slides[]` (matched by `slide_number`) are updated in place while all untouched slides, masters, and footers stay intact!
  - Use **`mode: "from_template"`** with **`template_rel`** when authoring a new deck from a master template.
- **`slides[]`**: Specify each created or edited slide cleanly:
  - `slide_number`, `layout_index`, `narrative_role`, `edit_reason` (logged verbatim into `slide-diff-ledger.json`),
  - `title`, concise `bullets[]` (`<= 6` bullets, `<= 140` words / `<= 280` CJK chars),
  - `image_rel` (real `/input/` figure file only; never placeholders), `verified_metrics[]`, `speaker_notes`, `source_anchors[]` (`snap_quote_5level`), and `uncertainty_note`.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/ppt_engine.py build \
  --spec /app/work/deck-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Inspect rendered `/app/output/academic-presentation-slide*.png` previews visually for layout integrity and zero text overflow; fix any `--strict` issue until `validation.json` reports `PASS`.

## Non-Negotiable Slide Editing & Generation Rules

1. **Zero Collateral Damage on Untouched Slides**: In `edit_existing` mode, modify only targeted slide/shape slots and leave untouched slides, masters, and footers intact.
2. **Traceable Slide-by-Slide Diff Ledger**: Log every localized change (`before_title`, `after_title`, `action`, `reason`) in `slide-diff-ledger.json` for clean audit and rollback.
3. **Verbatim Numeric, Figure & Quote Fidelity**: Never alter source metrics from memory or insert dummy figure placeholders; anchor every slide to `/input/` via `snap_quote_5level`.
4. **Honest Technical vs Scientific Boundary**: Technical file checks confirm openability and grounding only; never claim they certify scientific validity or presentation quality.

## Deliverables Under `/app/output/`

- `academic-presentation.pptx` (editable `.pptx`), plus rendered `academic-presentation.pdf` & `academic-presentation-slide*.png`
- `result.json`, `slide-plan-table.csv`, `speaker-notes.md`, `slide-diff-ledger.json`, `input-provenance-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_pptx_deck.py`

In your final reply, concisely summarize created or locally edited slides, preserved untouched slides/masters, diff ledger entries, grounded metrics and rendered preview checks, and `/app/output/` deliverables.
