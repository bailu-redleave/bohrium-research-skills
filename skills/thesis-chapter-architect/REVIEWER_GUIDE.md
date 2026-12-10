# Reviewer Guide — `thesis-chapter-architect`

## Inspection Checklist

1. **Native Workorder Support**: `scripts/thesis_engine.py init` automatically parses `/input/organizer-edit-workorder.json` and enforces 100pct target coverage in `build --strict`.
2. **Real Editable Chapters**: Emits revised editable Markdown/text chapters under `/app/output/chapters/` and scans every emitted chapter to guarantee zero leftover `forbidden_legacy_variants`.
3. **Minimal-Diff & Grounded Traceability**: `chapter-diffs.csv` anchors every `original_excerpt` against `/input/` via `snap_quote_5level`, and `claim-source-map.csv` separates verified facts from `author_confirmation_required` gaps.
4. **Independent Re-verification**: Every run generates `/app/output/verify_thesis_revision.py` to independently audit emitted chapters, legacy-term leaks, diff/claim ledgers, and input SHA-256 immutability.
5. **Local Reproducibility**: Run `python3 -B -m unittest discover -s tests -v` and `python3 -B benchmarks/run_ablation.py` to verify end-to-end execution and all 6 deterministic ablation probes.
