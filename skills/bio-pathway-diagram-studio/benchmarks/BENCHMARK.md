# Offline Synthetic Ablation Benchmark (`scientific-schematic-studio`)

> **Disclaimer**: All 6 probes in `run_ablation.py` use **synthetic offline control fixtures**. They are NOT formal evaluation test cases or official platform scores.

## Covered Failure Modes (6 Probes)
1. Activation vs inhibition polarity flip detection against quoted source evidence (zero false positive on aligned edges).
2. Numeric unit-swap detection (`10 mM` diagram badge vs `10 uM` quote).
3. Multi-compartment biological pathway SVG with inline geometric arrows/T-bars, selectable `<text>`, synchronized legend, 0 overlaps, 0 canvas clips.
4. Non-destructive source-preserving SVG edit (100% untouched layer retention, zero `ns0:` namespace pollution).
5. Raw red+green colorblind conflict detection vs clean Okabe-Ito default palette.
6. End-to-end real PDF (`%PDF-`) + 300-DPI PNG rendering with non-blank ink verification and runnable `reproduce.py`.

## Run
```bash
python3 -B benchmarks/run_ablation.py
```
