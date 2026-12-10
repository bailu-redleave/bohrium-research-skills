---
name: rq-driven-retriever
description: Structured research-question decomposition, Kahn-DAG query planning, controlled synonym/bilingual term expansion, multi-round gap-filling retrieval, explicit stopping-rule governance, and 100pct all-record screening with verbatim quote grounding over finite local literature snapshots. Use when breaking complex research questions into dependent sub-questions, planning search rounds, screening candidate records, deduplicating exports, and resolving conflicting evidence.
---

# Research-Question-Driven Retriever (`v1.0.0`)

Turn complex multi-facet research questions into structured sub-questions, acyclic prerequisite/parallel query plans, transparent multi-round screening over 100% of provided records, and explicit stopping decisions — with zero fabricated citations or live-database overclaims.

## Fast 2-Step Workflow

### Step 1: Inventory Snapshot & Auto-Cluster Duplicates (`init`)

```bash
python3 /skills/weekly-skill/scripts/rq_search_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/records-inventory.csv`. Inspect the exact research question(s), `output_contract` fields, every discovered paper/record, auto-detected duplicate clusters (`DUP_01`, ...), and any explicitly labelled synthetic input fixtures (e.g., `search09` duplicate exports or conflicting opinions — treat them as input fixtures, not ground-truth answers).

### Step 2: Populate RQ Plan, Write Synthesis & Build Verified Bundle (`build`)

Update `/app/work/rq-plan.starter.json` -> `/app/work/rq-plan.json`:
- **`sub_questions[]`**: Decompose into atomic `SQ1..SQk` with `depends_on[]` (for Kahn DAG prerequisite vs parallel staging), 6 `facets` (`object`, `mechanism`, `method`, `time_range`, `comparator`, `evidence_req`), and `term_expansion` (`canonical_terms`, `synonyms_or_abbreviations`, `bilingual_or_variants`, `divergence_guard`).
- **`search_rounds[]`**: Log monotonic rounds (`round_id`, `subq_ids`, `query_terms`, `hits_found`, `new_unique_hits`, `gap_or_adjustment`).
- **`screening_decisions[]`**: Assign EVERY record in `records-inventory.csv` an explicit disposition (`included`, `excluded`, `duplicate_merged`, `conflict_flagged`, `unreadable_quarantined`) with `matched_subq_ids[]` and factual `rationale`. Never mark two identical copies in the same duplicate cluster as both `included`.
- **`subquestion_evidence[]`**: Link key evidence to `subq_id`, `record_id`, `source_rel`, and exact `verbatim_quote` from the input text.
- **`stopping_decision`**: State explicit `criterion` (`evidence_sufficient`, `marginal_gain_low`, `escalate_human`, or `snapshot_exhausted`), factual `justification`, and `remaining_gaps[]`.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/rq_search_engine.py build \
  --spec /app/work/rq-plan.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warnings (DAG cycle, unscreened record, duplicate double-inclusion, ungrounded quote, missing exception, or scope overclaim) and rebuild.

## Non-Negotiable Grounding & Scope Rules

1. **100% All-Record Screening**: Every record/file in the snapshot must receive an explicit disposition and rationale — zero silent omissions.
2. **Acyclic Prerequisite Planning**: Express dependencies honestly in `depends_on[]`; the engine verifies DAG acyclicity via Kahn topological sort and emits `query-plan-dag.json`.
3. **Preserve Conflicts & Labelled Fixtures**: Never silently erase conflicting opinions or merge duplicate exports without logging `duplicate_merged` / `conflict_flagged`; explicitly note synthetic fixtures (e.g., `search09`) as input fixtures.
4. **Finite Snapshot Honesty**: Never claim live remote database queries, global recall, or fabricated human expert review; state remaining evidence gaps transparently.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with sub-questions, DAG stages, rounds, screening ledger, grounded evidence, stopping decision, and scorecard)
- `search-report.md`, `screening-ledger.csv`, `query-plan-dag.json`, `operations-log.json`, `validation.json`
- Standalone `verify_search_plan.py` (verifies DAG acyclicity, 100% screening coverage, and input SHA-256 immutability)

In your final reply, concisely summarize the sub-question DAG stages, round-by-round retrieval progression, screening counts (`included`/`excluded`/`duplicate_merged`/`conflict_flagged`), stopping decision, key evidence with sources, and `/app/output/` deliverables.
