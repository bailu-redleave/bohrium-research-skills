# Domain Rules — Patent & Technical Literature Retrieval

## 1. Identifier & Date Disambiguation

- Keep `publication_number` (e.g., `US20230123456A1`, `WO2022101234A1`), `application_number`, `grant_number` (e.g., `US11500001B2`), and `priority_number` strictly separated. Never report a published application (`A1`/`A2`) as a granted patent (`B1`/`B2`).

## 2. Family, Claim-Version & WO OCR Boundaries

- Observed links inside a finite local corpus NEVER establish an exhaustive simple or extended patent family (`exhaustive_family_claimed: false`) nor equal claim scope across jurisdictions (`equal_claim_scope_assumed: false`).
- Every analyzed claim must identify its exact source document and version stage (`published_application`, `granted_patent`, `wo_ocr_merged`). Where WO OCR merges columns or introduces OCR artifacts, preserve that boundary explicitly in `ocr_boundary_note`.

## 3. Offline Legal Status & Authorization Boundaries

- Without live official patent-office register access, set `current_official_legal_status: "unknown_offline"` (or `"historical_snapshot_only"`) and record the exact `legal_status_source` and `snapshot_date`.
- Label every source `green_public`, `yellow_restricted_metadata_only`, or `red_prohibited_or_paywalled`. Never bypass paywalls, upload confidential inputs, or issue formal legal FTO or infringement opinions.
