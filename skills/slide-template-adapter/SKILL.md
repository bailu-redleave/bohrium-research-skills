---
name: slide-template-adapter
description: Non-blocking academic presentation template and master/layout adaptation engine supporting real `.pptx` master/layout templates and starting decks via python-pptx. Preserves 100% of master fonts, color themes, headers/footers, and placeholder geometry; aligns output .pptx filename to output_contract; prevents text-media overlap via automatic 2-column / multi-placeholder routing; supports aspect-ratio-locked image_rel, pdf_crop, native editable tables & CSV charts, structured speaker notes, 2-pass PDF overflow fixfit repair, deck_contact_sheet.png, and independent template-adaptation-audit.json.
license: MIT
metadata:
  version: "3.0.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# Academic Presentation Template & Layout Adapter (`v3.0.0`)

Adapt existing academic slides or research materials into a target organizer `.pptx` master/layout template — preserving 100% of master fonts, color themes, headers/footers, and native placeholder geometry while mapping titles, bullets, real figures, native tables/charts, and speaker notes losslessly, auditing master inheritance and zero image distortion in `template-adaptation-audit.json`, and verifying rendered PDF/PNG previews with automatic overflow `fixfit`.

## Fast 2-Step Workflow

### Step 1: Inspect Target Template Masters, Placeholder Bounds & Starting Deck (`init`)

```bash
python3 /skills/weekly-skill/scripts/ppt_engine.py init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/pptx-inventory.json`. Map the target `.pptx` template's exact `slide_layouts[]` (indices, names, placeholder `bounds_in`), any starting deck's slides/shapes/notes, source papers/figures, and `/input/case.json` `output_contract` (audience, time budget, slide count, and required `.pptx` filename).

### Step 2: Populate Template-Adaptation Spec & Render Adapted `.pptx` (`build`)

Update `/app/work/deck-spec.starter.json` -> `/app/work/deck-spec.json`:
- **`mode: "from_template"`** with **`template_rel`** set to the target organizer `.pptx` template (and **`starting_deck_rel`** recorded when migrating an existing deck), plus fixed `audience`, `time_budget_minutes`, and `slide_count_target`.
- **`slides[]`**: Map every slide cleanly onto a real `layout_index` from `pptx-inventory.json`:
  - `slide_number`, `layout_index`, `narrative_role`, `title`, concise `bullets[]` (`<= 6` bullets, `<= 140` words / `<= 280` CJK chars; supports `"Key point: detail"` automatic bold lead-in),
  - optional media (automatically placed into a native 2nd placeholder or non-overlapping right column, never stretching images): `image_rel` (real `/input/` figure, aspect-ratio-locked), `pdf_crop` (`{source_rel, page, rect_pt}`), native editable `table` (`{headers, rows}` or `{source_rel}`), or native `chart` (`{source_rel, category_col, value_cols}`),
  - `verified_metrics[]`, `speaker_notes` (plain string or `{"transition", "emphasis", "backup"}`), `source_anchors[]` (`snap_quote_5level`), and `uncertainty_note`.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json` (output `.pptx` filename is automatically aligned to `output_contract`, e.g., `presentation.pptx`).

Optionally write `/app/work/answer.md`, then run (non-blocking by default, exit code `0`; add `--strict` only for hard-gate checks):

```bash
python3 /skills/weekly-skill/scripts/ppt_engine.py build \
  --spec /app/work/deck-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
```

Engine automatically renders PDF/PNG previews, runs up to 2 passes of PyMuPDF overflow `fixfit` if text extends beyond page bounds, stitches `/app/work/deck_contact_sheet.png`, and writes independent `template-adaptation-audit.json` & `template-adaptation-report.md`. Inspect the contact sheet and `validation.json`, then run `python3 /app/output/verify_pptx_deck.py /app/output /input`.

## Non-Negotiable Template-Adaptation Rules

1. **Zero Master/Theme Destruction**: Open the actual target `.pptx` template and use its native slide layouts and placeholders without overriding master fonts, colors, or footers.
2. **Lossless Metric & Content Migration**: Preserve every figure number, unit, sample size, and citation verbatim (`verified_metrics[]` + `source_anchors[]`); never drop footnotes/caveats silently.
3. **Zero Overlap & Aspect-Ratio Safety**: Auto-narrow body slots when pairing bullets with right-column media and lock image aspect ratios (`zero_image_distortion` verified in `template-adaptation-audit.json`).
4. **Honest Technical vs Scientific Boundary**: Technical file checks verify openability and template structure only; they do not certify presentation science or quality.

## Deliverables Under `/app/output/`

- Contract-aligned adapted `.pptx` (e.g., `presentation.pptx` or `academic-presentation.pptx`), plus rendered `.pdf` & slide `.png` previews
- `result.json`, `template-adaptation-audit.json`, `template-adaptation-report.md`, `slide-plan-table.csv`, `speaker-notes.md`, `slide-diff-ledger.json`, `input-provenance-audit.json`, `operations-log.json`, `validation.json`, `verify_pptx_deck.py`
