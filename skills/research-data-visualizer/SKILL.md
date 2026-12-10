---
name: research-data-visualizer
description: Publication-grade research data visualization engine supporting CSV/TSV/JSON tables and native SQLite databases (such as complete UCI Concrete/Iris-Bezdek/Wine snapshots). Automates data profiling, exact row-count reconciliation, chart-type and encoding selection, Okabe-Ito colorblind-safe and grayscale-readable styling, zero-baseline bar enforcement, explicit error-bar definitions, editable SVG + vector PDF + 300-DPI PNG export, standalone figure captions, and strict dataset-provenance honesty. Use when turning scientific datasets into reproducible publication figures.
---

# Research Data Visualizer (`v1.0.0`)

Turn real scientific tables and SQLite databases into reproducible, submission-ready publication figures (`.svg` + `.pdf` + 300-DPI `.png`) — reconciling exact row counts (`N`), cleaning rules, chart-type justification, Okabe-Ito colorblind-safe palettes, non-truncated baselines, explicit error-bar definitions, and standalone captions without relabeling legacy baselines or fabricating external approvals.

## Fast 2-Step Workflow

### Step 1: Profile CSV/TSV Tables & SQLite Databases (`init`)

```bash
python3 /skills/weekly-skill/scripts/viz_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/data-profile.json`. Inspect exact table row counts (e.g., Concrete `1030`, Iris Bezdek variant `150`, Wine `178`), SQLite table names, missing/duplicate row counts, numeric distributions, categorical levels, and `/input/case.json` `output_contract`.

### Step 2: Populate Visualization Spec & Render Publication Bundle (`build`)

Update `/app/work/viz-spec.starter.json` -> `/app/work/viz-spec.json`:
- **`cleaning_rules[]`**: Document exact missing-value, duplicate, and outlier handling (never silently drop or impute rows).
- **`charts[]`**: Configure each chart backed directly by `/input/` (`source_rel`, optional `table_name` for SQLite):
  - `chart_type` (`scatter`, `box`, `bar_with_error`, `line`, `histogram`, `heatmap_corr`, or `passthrough`),
  - `x_col`, `y_col`, optional `group_col`, `title`, `x_label`, `y_label`, `units_note`,
  - **`reported_n`** (reconciled deterministically against actual source row count),
  - **`error_bar_definition`** (`sd`, `se`, `ci95`, `iqr`, `none`), **`truncated_baseline: false`**, **`colorblind_safe_palette: true`**,
  - `selection_rationale`, `rejected_alternatives`, and standalone **`figure_caption`**.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/viz_engine.py build \
  --spec /app/work/viz-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Inspect rendered `/app/output/*.png` visually to verify legibility, axis labels, and zero overlap; fix any `--strict` warning until `validation.json` reports `PASS`.

## Non-Negotiable Visualization Discipline

1. **Real Data & Exact `N` Reconciliation**: Plot directly from `/input/` CSV/TSV/SQLite rows and match `reported_n` exactly to actual source rows.
2. **Honest Encoding & Accessibility**: Use Okabe-Ito colorblind-safe colors + distinct markers; never truncate bar baselines (`truncated_baseline: false`) or omit error-bar definitions (`SD`/`SE`/`95pct CI`).
3. **Publication Export & Reproducibility**: Emit editable SVG (`svg.fonttype='none'`), PDF (`pdf.fonttype=42`), 300-DPI PNG, `figure-captions.md`, and `plot_repro.py`.
4. **Dataset Version Honesty**: Never relabel legacy paper cases/old baselines as the current dataset snapshot or fabricate author/organizer approvals.

## Deliverables Under `/app/output/`

- `<basename>.svg`, `<basename>.pdf`, `<basename>.png` (editable vector + 300-DPI publication raster)
- `result.json`, `figure-captions.md`, `viz-summary-stats.csv`, `data-provenance-audit.json`, `viz-spec.snapshot.json`, `plot_repro.py`, `operations-log.json`, `validation.json`
- Standalone `verify_data_viz.py` (verifies exported SVG/PNG/PDF files, captions, and input SHA-256 immutability)

In your final reply, concisely summarize profiled datasets/SQLite tables and exact row counts, chart-type and encoding choices, accessibility/baseline checks, and `/app/output/` deliverables.
