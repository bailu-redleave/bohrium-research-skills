# `figure-text-bilingual-fixer` (`v2.4.1`)

Reusable G04 skill for correcting scientific figure labels, symbols, formulas, long titles, threshold deletions, and Chinese/English/bilingual figure typography (`challenge-f2630d48`).

## Highlights (`v2.4.0`)
- **Vision-First Track A Primary Workflow**: `init` packs zero-truncation `terms.json` + `keep_terms` + `font_rules.json` into `edit-prompt-pack.md`; `audit` generates `Before | After | Diff(x5)` (`audit_sheet.png`) and native-resolution 2x2 quadrant tiles (`audit_tiles/`) for crisp visual inspection; clean verified edits deliver directly (`edit_mode: "model_direct"`) with zero box-clipping or seam risk.
- **Zero-False-Positive Contract Gate (`build` + `verify_labels_fix.py`)**: Hard-enforces objective Harbor output contracts (valid modified PNG, exact requested language version without stray extra variant PNGs, `en` mode zero-CJK purity, complete verified `labels_check.json`, contract-compliant `result.json` with `status: "completed"`), while keeping heuristic metrics (glossary hints, mixed-Latin notes, protected MAE, seam ΔE) as strictly non-blocking `warnings`.
- **Optional Zero-Drift Rescue Tools**: Zero-shift exact pixel-union feathered back-compositing (`composite`) if non-target graphics visibly drift, plus deterministic Pillow `typeset.py` fallback (baseline-shifted sub/superscripts, cmap fallback, `background: "auto"`, `rotation: 90`).

## Quick Verification
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
