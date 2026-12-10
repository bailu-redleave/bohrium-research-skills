---
name: bio-pathway-diagram-studio
description: Source-bound biological mechanism and signaling pathway diagram studio producing layered, human-editable vector SVGs, source-preserving SVG edits, and publication-grade data charts with real PDF and 300-DPI PNG exports. Enforces biological entity naming (italic genes vs upright proteins, complexes, subcellular compartments), distinct regulatory arrowheads (activation arrow, T-bar inhibition, phosphorylation, ubiquitination, translocation, binding, cleavage), polarity-reversal blocking, legend-canvas bijection, AABB overlap/clipping audits, Okabe-Ito colorblind-safe palettes, and 5-level lossless quote provenance.
license: MIT
metadata:
  version: "1.0.0"
  compatibility: "Python 3.9+ stdlib SVG core; optional PyMuPDF/CairoSVG/rsvg-convert/Inkscape/Pillow/Matplotlib with safe fallback"
---

# Biological Mechanism & Pathway Diagram Studio (`v1.0.0`)

Generate or non-destructively edit verifiable, publication-ready biological mechanism and signaling pathway diagrams (`biological_mechanism_pathway`, `figure03`, and source-data charts) — preserving layered editable SVG sources, exact biological entity/compartment semantics, activation-vs-inhibition polarity, synchronized legends, and real rendered PDF/300-DPI PNG previews.

## Fast 2-Step Workflow

### Step 1: Inventory Biological Sources, Existing SVGs, Data Tables & Backends (`init`)

```bash
python3 /skills/weekly-skill/scripts/schematic_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/case-brief.md`, `/app/work/material-index.json`, and `/app/work/svg-inventory.json` (if existing `.svg` inputs exist). Ground every pathway node, interaction, compartment, and chart data point strictly in the primary biological sources and actual source data files under `/input/` (never assume content from labels).

### Step 2: Model Biological Pathway / Source-Preserving SVG Edit / Chart (`build`)

Update `/app/work/schematic-spec.starter.json` -> `/app/work/schematic-spec.json` (plus `/app/work/answer.md`):
- **Biological Entities & Naming**: Separate italic genes/species (`italic_terms[]`) from upright proteins, complexes, metabolites, cell types, and subcellular compartments (`extracellular`, `plasma_membrane`, `cytoplasm`, `nucleus`, `mitochondria`, `er_golgi` via `compartments[]` + `layout: "compartment_grid"`). Attach `source_ref: {source_id, location, quote}` to every entity and edge.
- **Regulatory Semantics (Zero Polarity Reversal)**: Use exact relation verbs — `activate`/`promote`/`induce`/`phosphorylate`/`transcribe` (solid triangle arrow), `inhibit`/`repress`/`suppress`/`block`/`dephosphorylate`/`ubiquitinate` (vermilion T-bar blunt end), `bind`/`recruit` (circle end), `catalyze`/`cleave` (diamond), `translocate`/`flow` (chevron), `feedback` (dashed loop), and `uncertain` (dashed open-V `?` whenever direction or evidence is ambiguous).
- **Source-Preserving SVG Edit (`mode: "svg_edit"`)**: When editing existing vector diagrams, pass `source_svg` and minimal `operations[]` (`replace_text`, `replace_color`, `set_stroke_width`, `italicize_terms`, `move_element`, `scale_rect_bar`, `add_text_annotation`) to preserve original layers, IDs, and namespaces cleanly without redrawing from scratch.
- **Data Charts & Complex Multi-Panel Figures**: Use `mode: "chart"` (or `passthrough_svg` with Matplotlib `svg.fonttype='none'`, `pdf.fonttype=42`) backed strictly by actual `/input/` source data tables.
- **Legend & Visual Self-Check**: Keep `show_legend: true` (deterministic 1-to-1 bijection with plotted categories/relations) and Okabe-Ito colorblind-safe colors.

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

Inspect every rendered `/app/output/*.png` visually to verify compartment boundaries, non-overlapping labels, arrowhead/T-bar orientation, and legend alignment; adjust `gap_x`/`gap_y` or `tier` and rebuild if crowded.

## Deliverables Under `/app/output/`

- Editable layered `<basename>.svg` (selectable `<text>`, inline geometric arrowheads/T-bars) + real rendered `<basename>.pdf` and 300-DPI `<basename>.png`
- `entity-relation-provenance.csv`, `export-audit.json`, `schematic-spec.snapshot.json`, `reproduce.py`, `schematic-report.md`, `validation.json`, `result.json`

In your final reply, concisely summarize verified biological entities/compartments, regulatory edge polarities, source-preserving edits or chart provenance, visual PNG inspection notes, and `/app/output/` deliverables.
