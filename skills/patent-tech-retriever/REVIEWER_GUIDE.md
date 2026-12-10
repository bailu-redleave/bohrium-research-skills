# Reviewer Guide — `patent-tech-retriever` (`v1.0.0`)

## Core Audit Mechanisms

1. **Canonical Patent Number Normalization & Role Separation** (`scripts/patent_engine.py`):
   - Normalizes `US`/`WO`/`EP`/`CN`/`JP`/`KR` identifiers + kind codes and blocks conflating `A1`/`A2` publication numbers into `grant_number`.
2. **Non-Exhaustive Family & WO Merged-OCR Boundaries**:
   - Rejects `exhaustive_family_claimed=True` or `equal_claim_scope_assumed=True` on finite local corpora and requires explicit `ocr_boundary_note` whenever WO merged-OCR claim versions are analyzed.
3. **Offline Legal-Status Epistemic Guard & 3-Tier Authorization**:
   - Enforces `unknown_offline` / `historical_snapshot_only` with `legal_status_source` + `snapshot_date`, labels every source `green_public` / `yellow_restricted_metadata_only` / `red_prohibited_or_paywalled`, and blocks unnegated FTO/infringement legal verdicts or paywall-bypass claims.
4. **Independent Replay Verification** (`/app/output/verify_patent_audit.py`):
   - Independently re-verifies ledger completeness, non-exhaustive family boundaries, and input SHA-256 immutability.
