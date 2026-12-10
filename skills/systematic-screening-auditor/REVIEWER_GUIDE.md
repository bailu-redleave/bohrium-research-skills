# Reviewer Guide — `systematic-screening-auditor` (`v1.0.0`)

## Core Audit Mechanisms

1. **PRISMA Two-Stage Count Closure** (`scripts/screening_audit_engine.py`):
   - Deterministically enforces `identified - duplicates_removed - unreadable_quarantined == screened == included + excluded + pending_human_confirmation` and checks reported totals against actual decision rows.
2. **Coded Exclusions, Duplicate Integrity & Dual-Reviewer Arbitration**:
   - Blocks vague `"irrelevant"` exclusions and undefined reason codes, blocks double-including duplicates from the same cluster, and requires explicit `arbitration_log[]` rationale whenever `reviewer_a != reviewer_b`.
3. **Independent Replay Verification** (`/app/output/verify_prisma_screening.py`):
   - Independently re-verifies PRISMA count closure, ledger completeness, and input SHA-256 immutability.
