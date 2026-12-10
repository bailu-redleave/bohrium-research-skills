---
name: academic-deck-authoring-studio
description: "Comprehensive academic presentation authoring, template adaptation, and localized slide editing studio preserving organizer .pptx masters/layouts, enforcing fixed audience/time/slide-count constraints, verbatim source-anchor & numeric grounding, real aspect-ratio-locked figures, speaker notes, LibreOffice PDF/PNG previews, and verify_pptx_deck.py."
---

# Academic Presentation Authoring Studio (`academic-deck-authoring-studio` v1.0.0)

Transform a scientific paper and organizer `.pptx` master/layout template into an openable, editable academic slide deck (`academic-presentation.pptx`) tailored to a fixed audience, time budget, and slide count — preserving master styling, grounding every metric and claim verbatim in `/input/`, enforcing concise slide readability, exporting speaker notes and rendered PDF/PNG previews, and avoiding fabricated figures or unsupported quality certifications.

## Fast 2-Step Workflow

### Step 1: Inventory Research Paper, Figures & `.pptx` Template (`init`)

```bash
python3 /skills/weekly-skill/scripts/ppt_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/pptx-inventory.json`. Inspect the source paper, available figure image files, `.pptx` slide master & layout indices/names, fixed audience/time/slide-count constraints, and `/input/case.json` `output_contract`.

### Step 2: Populate Deck Spec & Build Editable `.pptx` + Rendered Previews (`build`)

Update `/app/work/deck-spec.starter.json` -> `/app/work/deck-spec.json`:
- **`mode: "from_template"`** with exact **`template_rel`** (from `/input/`), `deck_title`, `audience`, `time_budget_minutes`, and exact **`slide_count_target`**.
- **`slides[]`**: Define every slide cleanly:
  - `slide_number`, `layout_index` (matching `pptx-inventory.json`), `narrative_role` (e.g., `title_and_thesis`, `motivation_gap`, `methods_pipeline`, `key_results`, `ablation_comparison`, `limitations_conclusions`),
  - `title`, concise `bullets[]` (`<= 6` bullets, `<= 140` words / `<= 280` CJK chars — NEVER dump raw paragraphs!),
  - `image_rel` (ONLY real image files under `/input/`; aspect-ratio locked; never use placeholders!),
  - `verified_metrics[]` (numbers checked verbatim against `/input/`), `speaker_notes`, `source_anchors[]` (`source_rel`, `locator`, verbatim `quote` verified via `snap_quote_5level`), and `uncertainty_note`.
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

Inspect rendered `/app/output/academic-presentation-slide*.png` previews visually for text overflow, overlap, or figure clipping; fix any `--strict` issue until `validation.json` reports `PASS`.

## Non-Negotiable Presentation Discipline

1. **Preserve Master & Layouts**: Open the organizer's actual `.pptx` template and populate its native layouts rather than destroying master branding/footers.
2. **Concise Slides + Grounded Metrics**: Cap per-slide text density, preserve every number verbatim from `/input/`, and bind every slide to `source_anchors[]` and `speaker_notes`.
3. **Real Figures Only**: Insert only verified `/input/` figure files (aspect-ratio-locked) or honest source-bound summaries; never insert dummy placeholders or invented curves.
4. **Honest Technical vs Scientific Boundary**: Technical file/XML checks verify openability and grounding only — never claim they certify scientific validity or presentation quality.

## Deliverables Under `/app/output/`

- `academic-presentation.pptx` (editable `.pptx`), plus rendered `academic-presentation.pdf` & `academic-presentation-slide*.png` (when LibreOffice is present)
- `result.json`, `slide-plan-table.csv`, `speaker-notes.md`, `slide-diff-ledger.json`, `input-provenance-audit.json`, `operations-log.json`, `validation.json`
- Standalone `verify_pptx_deck.py` (verifies openable PPTX XML, slide count, speaker notes, diff ledger, and input SHA-256 immutability)

In your final reply, concisely summarize slide narrative arc and count, template/layout usage, verbatim grounded metrics and figures, visual preview inspection, scope limitations, and `/app/output/` deliverables.

> **Organizer Scope Guard (ppt-9508e25f)**: Technical file and XML checks verify openability and grounding only; never claim they certify presentation science or quality.
