# Reviewer Guide — `bio-pathway-diagram-studio`

1. **Layered Editable SVG + Real PDF/PNG**: Emits human-editable `<basename>.svg` (selectable `<text>`, inline geometric arrowheads/T-bars, subcellular compartment bands) plus real `<basename>.pdf` and 300-DPI `<basename>.png`.
2. **Biological Semantic & Polarity Guardrails**: Distinguishes activation/phosphorylation/transcription vs T-bar inhibition/dephosphorylation/ubiquitination vs binding/recruitment/translocation/cleavage, catching polarity reversals against source quotes.
3. **Source-Preserving SVG Editing & Charts**: Supports non-destructive `svg_edit` preserving existing layers/IDs/namespaces plus actual source-data `chart` rendering.
4. **Reproducible Local Evidence**: Run `unittest` and `benchmarks/run_ablation.py` against local synthetic fixtures.
