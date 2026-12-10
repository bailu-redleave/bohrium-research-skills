---
name: exp-workflow-diagram-studio
description: Source-bound experimental setup, apparatus schematic, and research technical-route workflow diagram studio producing layered human-editable SVGs, source-preserving SVG edits, and actual source-data charts with real PDF and 300-DPI PNG exports. Enforces apparatus component labeling with verified units/conditions, sequential stage/module grouping, sample-flow vs signal-readout vs control-loop semantics, legend-canvas bijection, AABB overlap/clipping audits, Okabe-Ito colorblind-safe palettes, and 5-level lossless quote provenance.
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib SVG core; optional PyMuPDF/CairoSVG/rsvg-convert/Inkscape/Pillow/Matplotlib with safe fallback"
---

# Experimental Setup & Research Workflow Diagram Studio (`v1.0.0`)

Generate or non-destructively edit verifiable, publication-ready experimental apparatus schematics and research technical-route diagrams (`apparatus_and_technical_route`, `figure03`, and source-data charts) — preserving layered editable SVG sources, exact apparatus parameters/units, clear stage/module flow, synchronized legends, and real rendered PDF/300-DPI PNG previews.

## Fast 2-Step Workflow

### Step 1: Inventory Apparatus Specs, Workflow Sources, Existing SVGs & Backends (`init`)

```bash
python3 /skills/weekly-skill/scripts/schematic_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/case-brief.md`, `/app/work/material-index.json`, and `/app/work/svg-inventory.json` (if existing `.svg` inputs exist). Ground every apparatus component, operating parameter/unit, workflow stage, primary biological source, and chart value strictly in `/input/` files.

### Step 2: Model Apparatus/Workflow / Source-Preserving SVG Edit / Chart (`build`)

Update `/app/work/schematic-spec.starter.json` -> `/app/work/schematic-spec.json` (plus `/app/work/answer.md`):
- **Apparatus & Stage Modules**: Group physical subsystems or pipeline stages using `compartments[]` + `layout: "compartment_grid"` or `row_flow`/`top_down`. Preserve exact operating units (temperatures, flow rates, voltages, wavelengths, sample sizes) verbatim; attach `source_ref: {source_id, location, quote}` to every component and connector.
- **Typed Flow Connectors**: Distinguish `sample_flow`/`flow`/`sequence` (solid arrow), `signal_readout` (dashed teal chevron), `control_loop`/`feedback` (dashed amber loop), `data_output` (purple arrow), `activate`/`inhibit` (solid arrow vs vermilion T-bar when regulatory mechanisms appear), and `uncertain` (dashed open-V `?` when unverified).
- **Source-Preserving SVG Edit (`mode: "svg_edit"`)**: When editing existing vector diagrams, pass `source_svg` and minimal `operations[]` (`replace_text`, `replace_color`, `set_stroke_width`, `move_element`, `scale_rect_bar`, `add_text_annotation`) to preserve original layers, IDs, and namespaces cleanly without redrawing from scratch.
- **Data Charts & Multi-Panel Figures**: Use `mode: "chart"` (or `passthrough_svg` with Matplotlib `svg.fonttype='none'`, `pdf.fonttype=42`) backed strictly by actual `/input/` source data tables.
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

Inspect every rendered `/app/output/*.png` visually to verify non-overlapping labels, stage alignment, connector arrowheads, and legend clarity; adjust `gap_x`/`gap_y` or `tier` and rebuild if crowded.

## Deliverables Under `/app/output/`

- Editable layered `<basename>.svg` (selectable `<text>`, inline geometric arrowheads/T-bars) + real rendered `<basename>.pdf` and 300-DPI `<basename>.png`
- `entity-relation-provenance.csv`, `export-audit.json`, `schematic-spec.snapshot.json`, `reproduce.py`, `schematic-report.md`, `validation.json`, `result.json`

In your final reply, concisely summarize verified apparatus/workflow stages and parameters, connector semantics, source-preserving edits or chart provenance, visual PNG inspection notes, and `/app/output/` deliverables.
