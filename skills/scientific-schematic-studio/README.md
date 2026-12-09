# scientific-schematic-studio (v1.0.0)

Offline, deterministic **Editable Scientific Schematic SVG Builder, Source-Preserving SVG Editor & Journal Export Auditor** (`challenge-98e5a474`).

## Capabilities
- **Layered editable SVG generation** (`row_flow`, `top_down`, `compartment_grid`, `explicit`): selectable `<text>`, CJK+Latin text wrapping, italic gene/species support, inline geometric arrowheads & T-bars (no `<marker>` dropout), obstacle-detour Bezier routing, Okabe-Ito colorblind-safe palette, auto-synchronized legend.
- **Non-destructive SVG editing** (`svg_edit`): preserves untouched layers/IDs without `ns0:` namespace pollution, outputs before/after preservation diff.
- **Source-data chart mode** (`chart`): Matplotlib fallback with `svg.fonttype='none'`, `pdf.fonttype=42`, and Matplotlib 3.9+ `tick_labels=` compatibility.
- **10 deterministic checks**: 5-level quote provenance, activation-vs-inhibition polarity flip detector, unit-swap detector, legend sync, AABB overlap & viewBox clip audit, print font/stroke floor, red-green accessibility warning, PDF/PNG blank-image ink audit, `reproduce.py` export, and strict `output_contract` check.

## Quick Start
```bash
python3 scripts/schematic_engine.py init --case /input/case.json --input /input --work /app/work --output /app/output
python3 scripts/schematic_engine.py build --spec /app/work/schematic-spec.json --case /input/case.json --input /input --index /app/work/material-index.json --work /app/work --output /app/output
```

## Verification
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## License
MIT (see [LICENSE.txt](./LICENSE.txt)).
