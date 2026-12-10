# Reviewer Guide — `citation-fact-auditor` (`v1.0.0`)

## Core Audit Mechanisms

1. **Six Honest Review Facets (No Planted Defects)** (`scripts/fact_audit_engine.py`):
   - Audits `factual_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, and `academic_integrity`, accepting `pass_no_defect_found` / `needs_human_verification` honestly while cross-checking that any `issues_found` facet has concrete grounded `findings[]`.
2. **4-State Citation Support + Dual-Quote Lossless Grounding**:
   - Classifies every audited citation into `fully_supported`, `partially_supported`, `unsupported`, or `indeterminate` and snaps both `manuscript_quote` and `reference_quote` via `snap_quote_5level`.
3. **Speaker-Role Separation & Replay CLI** (`/app/output/verify_citation_audit.py`):
   - Separates `manuscript_author` claims from `cited_prior_work` statements and verifies 6-facet completeness and input SHA-256 immutability via `verify_citation_audit.py`.
