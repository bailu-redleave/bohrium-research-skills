---
name: academic-slide-editor
description: Non-blocking academic presentation generation and localized iterative editing engine supporting `edit_existing` (with shape_patches, automatic starting_deck_backup.pptx rollback, and untouched-slide preservation) and `from_template` modes via python-pptx. Supports contract-aligned .pptx output naming, non-overlapping 2-column media layout (aspect-ratio-locked image_rel, pdf_crop, native editable tables & CSV charts), bold lead-in bullets, structured speaker notes, verbatim source grounding (snap_quote_5level), 2-pass PDF overflow fixfit repair, deck_contact_sheet.png, and slide-diff-report.md.
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# Academic Presentation Generator & Localized Editor (`v3.0.0`)

Generate or iteratively edit editable academic `.pptx` slide decks while protecting untouched slides, master layouts, and footers from collateral corruption — saving an automatic rollback backup (`/app/work/starting_deck_backup.pptx`), recording every localized change in `slide-diff-ledger.json` & `slide-diff-report.md`, grounding numbers and quotes verbatim in `/input/`, preventing text-figure overlap, and verifying rendered PDF/PNG previews with automatic overflow `fixfit`.

## Fast 2-Step Workflow

### Step 1: Inventory Starting Deck, Shape IDs, Template Layouts & Sources (`init`)

```bash
python3 /skills/weekly-skill/scripts/ppt_engine.py init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/pptx-inventory.json`. Inspect every existing slide's `shape_id`, text preview, layout bounds, source papers/tables/figures, and `/input/case.json` `output_contract` (audience, time budget, slide count, and required `.pptx` filename).

### Step 2: Populate Generation or Localized-Edit Spec & Build Verified `.pptx` (`build`)

Update `/app/work/deck-spec.starter.json` -> `/app/work/deck-spec.json`:
- **Mode Selection**:
  - **`mode: "edit_existing"`** with **`starting_deck_rel`**: updates ONLY listed `slide_number` entries (supports `title`, `bullets[]`, surgical `shape_patches[]` by `shape_id` or `find`/`replace`, plus `image_rel` / `pdf_crop` / native `table` / native `chart` and `speaker_notes`) while preserving all untouched slides, masters, and footers intact and saving `/app/work/starting_deck_backup.pptx` for rollback.
  - **`mode: "from_template"`** with **`template_rel`**: creates a full deck directly on native master layouts without overriding master themes or footers.
- **Per-Slide Fields**:
  - `slide_number`, `layout_index`, `narrative_role`, `edit_reason`,
  - `title`, concise `bullets[]` (`<= 6` bullets, `<= 140` words / `<= 280` CJK chars; supports `"Key point: detail"` automatic bold lead-in),
  - optional media (automatically placed in non-overlapping right column or 2nd placeholder): `image_rel` (real `/input/` figure, aspect-ratio-locked), `pdf_crop` (`{source_rel, page, rect_pt}`), native editable `table` (`{headers, rows}` or `{source_rel}`), or native `chart` (`{source_rel, category_col, value_cols}`),
  - `verified_metrics[]`, `speaker_notes` (plain string or `{"transition", "emphasis", "backup"}`), `source_anchors[]` (`snap_quote_5level`), and `uncertainty_note`.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json` (output `.pptx` filename is automatically aligned to `output_contract`, e.g., `presentation.pptx`).

Optionally write `/app/work/answer.md`, then run (non-blocking by default, exit code `0`; add `--strict` only for hard-gate checks):

```bash
python3 /skills/weekly-skill/scripts/ppt_engine.py build \
  --spec /app/work/deck-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

Engine automatically renders PDF/PNG previews, runs up to 2 passes of PyMuPDF overflow `fixfit` if any text block extends past page bounds, and stitches `/app/work/deck_contact_sheet.png`. Visually inspect the contact sheet and `validation.json`, refine if needed, and verify via `python3 /app/output/verify_pptx_deck.py /app/output /input`.

## Non-Negotiable Slide Editing & Generation Rules

1. **Zero Collateral Damage & Rollback Safety**: In `edit_existing` mode, modify only targeted slides/shapes, keep untouched slides and masters byte-faithful, and retain `/app/work/starting_deck_backup.pptx`.
2. **Traceable Slide-by-Slide Diff Ledger**: Log every change (`before_title`, `after_title`, `media_added`, `shape_patches_applied`, `reason`) in `slide-diff-ledger.json` & `slide-diff-report.md`.
3. **Verbatim Numeric, Figure & Quote Fidelity**: Never alter source metrics from memory or insert dummy placeholders; anchor every slide to `/input/` via `snap_quote_5level`.
4. **Honest Technical vs Scientific Boundary**: Technical file checks verify openability and grounding only; never claim they certify scientific validity or presentation quality.

## Deliverables Under `/app/output/`

- Contract-aligned editable `.pptx` (e.g., `presentation.pptx` or `academic-presentation.pptx`), plus rendered `.pdf` & slide `.png` previews
- `result.json`, `slide-plan-table.csv`, `speaker-notes.md`, `slide-diff-ledger.json`, `slide-diff-report.md`, `input-provenance-audit.json`, `operations-log.json`, `validation.json`, `verify_pptx_deck.py`
