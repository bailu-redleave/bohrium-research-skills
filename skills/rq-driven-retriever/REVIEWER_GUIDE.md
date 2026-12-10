# Reviewer Guide — `rq-driven-retriever` (`v1.0.0`)

## Core Mechanisms to Audit

1. **Structured RQ Decomposition + Kahn DAG Scheduling** (`_compute_kahn_dag` in `scripts/rq_search_engine.py`):
   - Validates every `sub_questions[]` item for structured facets and `term_expansion.canonical_terms[]`, rejects cycles or unknown dependency IDs, and outputs deterministic `execution_stages[]` distinguishing prerequisite stages from parallel stages.
2. **100% All-Record Screening & Duplicate/Fixture Integrity**:
   - Extracts all records across JSON/JSONL/CSV/TSV/BibTeX/MD/TXT/PDF, assigns canonical keys (`DOI > arXiv > title > file`), auto-clusters duplicates (`DUP_01`, ...), detects explicitly labelled input fixtures (e.g., `search09`), blocks unscreened omissions, and blocks double-including duplicates.
3. **5-Level Lossless Quote Grounding & Explicit Stopping Criteria**:
   - Grounds `subquestion_evidence[].verbatim_quote` against actual `/input/` source files via `snap_quote_5level` and requires a valid stopping criterion (`evidence_sufficient`, `marginal_gain_low`, `escalate_human`, or `snapshot_exhausted`) with factual justification.
4. **Independent Replay Script** (`/app/output/verify_search_plan.py`):
   - Re-checks input SHA-256 immutability, Kahn DAG validity, screening ledger completeness, and stopping decision without requiring the main engine.
