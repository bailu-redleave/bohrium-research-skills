# Reviewer Guide — `paper-from-materials-architect`

1. **Editable 9-Section Manuscript**: Emits `/app/output/manuscript-draft.md` covering Abstract through Data Availability with explicit `[MISSING_MATERIAL_FLAG]` placeholders rather than fabricated data.
2. **Tri-Directional Numeric Fidelity**: Verifies `source_value_verbatim` against `/input/` via `snap_quote_5level`, against `manuscript_value_verbatim` via `check_literal_numbers_preserved`, and against `manuscript-draft.md`.
3. **Citation & Claim Integrity**: Binds every citation to its supported claim in `citation-claim-audit.csv`, flagging missing references honestly.
4. **Reproducible Local Suite**: Run `unittest` and `benchmarks/run_ablation.py` (6/6 deterministic probes).
