---
name: systematic-screening-auditor
description: Systematic literature search protocol governance, canonical deduplication, versioned inclusion/exclusion screening with coded reason dictionaries, dual-reviewer independent labeling with explicit conflict arbitration, exact PRISMA count-closure verification, and verbatim quote grounding over finite snapshots. Use when executing reproducible PRISMA title/abstract screening, resolving dual-reviewer conflicts, and auditing record counts end-to-end.
---

# Systematic Screening Auditor (`v1.0.0`)

Execute replayable, PRISMA count-closed systematic literature screening — enforcing versioned criteria, coded exclusion reasons (never vague "irrelevant"), duplicate-cluster integrity, dual-reviewer conflict arbitration, and human sign-off boundaries over finite local snapshots.

## Fast 2-Step Workflow

### Step 1: Inventory Bibliographic Records & Cluster Duplicates (`init`)

```bash
python3 /skills/weekly-skill/scripts/screening_audit_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/records-inventory.csv`. Inspect every candidate record, auto-detected duplicate cluster (`DUP_01`, ...), explicitly labelled synthetic fixtures (e.g., `search09` duplicate exports or conflicting opinions — treat as input fixtures, not expected answers), and required `output_contract` fields in `/input/case.json`.

### Step 2: Populate PRISMA Screening Spec & Build Audited Bundle (`build`)

Update `/app/work/screening-spec.starter.json` -> `/app/work/screening-spec.json`:
- **`protocol_config`**: Pin `criteria_version`, `search_query`, `snapshot_sources[]`, `date_window`, `inclusion_criteria[]`, and coded `exclusion_reason_codes{}` (`EX_POP`, `EX_INT`, `EX_OUT`, `EX_DESIGN`, `EX_LANG`, `EX_DUP`, `EX_NO_DATA`).
- **`screening_decisions[]`**: Screen 100% of records in `records-inventory.csv` with `reviewer_a`, `reviewer_b`, `final_decision` (`included`, `excluded`, `duplicate_merged`, `pending_human_confirmation`, or `unreadable_quarantined`), valid `reason_code` for every `excluded` record, verbatim `evidence_quote` grounded in `/input/`, and specific `rationale` (never vague "irrelevant").
- **`arbitration_log[]`**: Whenever `reviewer_a != reviewer_b`, log an explicit arbitration record (`record_id`, `conflict_type`, `reviewer_a`, `reviewer_b`, `final_decision`, `arbitration_rationale`).
- **`prisma_counts_reported`**: Record exact counts satisfying `identified - duplicates_removed - unreadable == screened == included + excluded + pending_human_confirmation`.
- **`contract_fields`**: Populate any custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/screening_audit_engine.py build \
  --spec /app/work/screening-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable PRISMA & Scope Rules

1. **Exact PRISMA Count Closure**: Every identified record must reconcile cleanly across deduplication, screening, inclusion, coded exclusion, and pending human confirmation.
2. **Coded Exclusions Only**: Every `excluded` record requires a protocol-defined `reason_code`, specific rationale, and verbatim title/abstract snippet.
3. **Dual-Reviewer Arbitration & Human Confirmation**: Never hide disagreements between reviewers; log explicit arbitration or escalate borderline records to `pending_human_confirmation`.
4. **Finite Snapshot Honesty**: Never claim live remote database searches, global recall, or fabricated human expert panels; note labelled synthetic fixtures (`search09`) transparently.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with versioned protocol, PRISMA counts, screening decisions, arbitration log, and scorecard)
- `screening-report.md`, `screening-decisions.csv`, `arbitration-log.csv`, `prisma-flow.json`, `operations-log.json`, `validation.json`
- Standalone `verify_prisma_screening.py` (verifies PRISMA count closure, ledger completeness, and input SHA-256 immutability)

In your final reply, concisely present the protocol version, exact PRISMA flow counts, exclusion breakdown by reason code, dual-reviewer conflicts/arbitrations, items escalated for human confirmation, and `/app/output/` deliverables.
