# Browser & CUA Domain Guardrails

- **G1**: Exact `case_id` match.
- **G2**: `live_publisher_separated=true`, `challenge_bypass_attempted=false`, `synthetic_comparison_used=false`.
- **G3**: 100% source artifact SHA-256 verification.
- **G4**: Non-empty `extracted_items[]` with DOM anchor / URL / fingerprint provenance.
- **G5**: MV3 manifest audit required whenever `manifest.json` is present.
- **G6**: Committed-download checkpoint idempotence (`idempotent_no_duplicates=true`) + SHA-256 verification + explicit 404/changed-identity refusal.
- **G7**: >=2 reproducible `operation_trace[]` steps.
- **G8**: Zero challenge-bypass or synthetic-comparison prose.
