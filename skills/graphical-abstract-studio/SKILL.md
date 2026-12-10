---
name: graphical-abstract-studio
description: Source-bound editable scientific graphical abstract studio producing high-hierarchy 3-panel visual summaries (Context/Challenge -> Core Mechanism/Method -> Key Quantitative Takeaway), source-preserving SVG edits, and actual source-data charts with real PDF and 300-DPI PNG exports. Enforces scannable label concision, exact numeric/unit fidelity, activation-vs-inhibition polarity protection, synchronized legends, AABB overlap/clipping audits, Okabe-Ito colorblind-safe palettes, and 5-level lossless quote provenance.
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib SVG core; optional PyMuPDF/CairoSVG/rsvg-convert/Inkscape/Pillow/Matplotlib with safe fallback"
---

# Editable Graphical Abstract Studio (`v1.0.0`)

Generate or non-destructively edit verifiable, journal-ready graphical abstracts (`graphical_abstract`, `figure03`, and source-data charts) — distilling complex papers into a scannable, layered editable vector visual narrative (`Challenge -> Mechanism/Method -> Verified Quantitative Outcome`) backed by real rendered PDF/300-DPI PNG exports and zero fabricated claims.

## Fast 2-Step Workflow

### Step 1: Inventory Paper Claims, Source Data, Existing SVGs & Backends (`init`)

```bash
python3 /skills/weekly-skill/scripts/schematic_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/case-brief.md`, `/app/work/material-index.json`, and `/app/work/svg-inventory.json` (if existing `.svg` inputs exist). Ground every takeaway headline, mechanism step, quantitative highlight, and chart series strictly in `/input/` primary sources.

### Step 2: Compose 3-Panel Graphical Abstract / Source-Preserving SVG Edit / Chart (`build`)

Update `/app/work/schematic-spec.starter.json` -> `/app/work/schematic-spec.json` (plus `/app/work/answer.md`):
- **3-Panel Narrative Hierarchy**: Structure horizontal/compartment panels cleanly (`compartments[]` + `layout: "compartment_grid"` or `row_flow`: Panel 1 Problem/Input -> Panel 2 Mechanism/Method -> Panel 3 Quantitative Outcome/Impact). Keep visual labels crisp and scannable while preserving exact numbers and units verbatim. Attach `source_ref: {source_id, location, quote}` to every core entity and arrow.
- **Semantic Flow & Polarity Protection**: Use `problem_to_method`, `method_to_result`, `key_takeaway`, `activate`/`inhibit` (solid arrow vs vermilion T-bar), `bind`, `transform`, and `uncertain` (`?` dashed) so regulatory or causal direction is never inverted.
- **Source-Preserving SVG Edit (`mode: "svg_edit"`)**: When refining an existing graphical abstract SVG, pass `source_svg` and minimal `operations[]` (`replace_text`, `replace_color`, `set_stroke_width`, `italicize_terms`, `move_element`, `scale_rect_bar`, `add_text_annotation`) to preserve existing layers, IDs, and namespaces cleanly.
- **Data Charts & Custom Visuals**: Use `mode: "chart"` (or `passthrough_svg` with Matplotlib `svg.fonttype='none'`, `pdf.fonttype=42`) backed strictly by actual `/input/` source data tables.
- **Legend & Visual Self-Check**: Keep `show_legend: true` (1-to-1 bijection with plotted categories/relations) and Okabe-Ito colorblind-safe colors.

```bash
python3 /skills/weekly-skill/scripts/schematic_engine.py build \
  --spec /app/work/schematic-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output
```

Inspect every rendered `/app/output/*.png` visually to verify focal hierarchy, generous whitespace, zero overlapping text, accurate numbers/units, and clean legend readability; refine spacing and rebuild if crowded.

## Deliverables Under `/app/output/`

- Editable layered `<basename>.svg` (selectable `<text>`, inline geometric arrows/T-bars) + real rendered `<basename>.pdf` and 300-DPI `<basename>.png`
- `entity-relation-provenance.csv`, `export-audit.json`, `schematic-spec.snapshot.json`, `reproduce.py`, `schematic-report.md`, `validation.json`, `result.json`

In your final reply, concisely summarize the 3-panel visual storyline, verified quantitative highlights, source-preserving edits or chart provenance, visual PNG inspection notes, and `/app/output/` deliverables.
