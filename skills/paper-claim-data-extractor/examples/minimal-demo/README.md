# Minimal Demo — Paper Claim & Data Extraction

Synthetic demo (`target-fields.json` + `paper.md` + `sample-case.json`) covering:
- `F01_bandgap` (`reported`, `measured_data`, `2.68 +/- 0.04 eV`, `p < 0.01 vs undoped TiO2 3.20 eV`)
- `F02_mechanism_hypothesis` (`reported`, `speculative` — hedged `"suggest ... may"`)
- `F03_cycle_stability` (`source_conflict` — Abstract `P01` says `91.5%` vs Table 1 `P02` says `89.0%`)
- `F04_surface_area_bet` (`not_reported`, `scalar: null` — explicitly NOT zero!)

Note: Synthetic example for unit testing only; not a formal platform case.
