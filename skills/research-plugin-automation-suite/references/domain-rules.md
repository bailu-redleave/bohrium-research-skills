# Domain Guardrails Reference

- **G1**: Exact `case_id` match.
- **G2**: `service_boundary.scope == 'organizer_local_only'`; never claim live external or Bohrium Scientific Space writes.
- **G3**: 100% source file retention with exact SHA-256 and attribution.
- **G4**: Explicit source-to-target `field_mappings[]`.
- **G5**: Explicit taxonomy (`new_insert`, `exact_duplicate`, `alias_merged`, `suspected_duplicate_review`, `conflict_quarantined`).
- **G6**: Real SQLite `transactional_commit=true`, `idempotence_verified=true` (delta=0), `rollback_restoration_verified=true`.
- **G7**: Real local Datasette HTTP pagination/filter/CSV/HTML traces (including explicit 404/refusals).
- **G8**: >=2 verifiable before/after `operation_trace[]` steps.
- **G9**: Structured failure & recovery event taxonomy.
- **G10**: Zero fabricated/simulated write or bypass claims.
