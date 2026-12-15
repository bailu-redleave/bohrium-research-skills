# Reviewer Guide — `figure-text-bilingual-fixer` (`v2.4.1`)

## Inspection Checklist
1. **Entry & Workflow (`SKILL.md`)**: Concise 3-step vision-first workflow (`init` -> AI image-model edit + `audit` visual inspection -> `build` & `verify_labels_fix.py`), directly addressing all 4 G04 rubric dimensions (text/symbol accuracy, language purity, typography/layout readability, non-target graphics preservation).
2. **Engine (`scripts/label_fix_guard.py`, `scripts/typeset.py`, `scripts/core_guardrails.py`)**:
   - `init`: zero-truncation `terms.json` & `keep_terms` prompt pack + container font & `resources.yaml` inventory + optional `grid_overlay.png`.
   - `audit`: read-only `Before | After | Diff(x5)` audit sheet + native-resolution 2x2 quadrant tiles (`audit_tiles/`).
   - `composite` / `typeset.py`: optional zero-drift feathered back-compositing (`align_shift=False` default) and deterministic Pillow fallback with baseline-shifted sub/superscripts & cmap fallback.
   - `build`: enforces objective Harbor contract invariants without false-positive `"partial"` regressions; all heuristic pixel/glossary/mixed-Latin checks are reported transparently in `warnings`.
3. **Tests & Ablation (`tests/`, `benchmarks/run_ablation.py`)**:
   ```bash
   python3 -B -m unittest discover -s tests -v
   python3 -B benchmarks/run_ablation.py
   ```
