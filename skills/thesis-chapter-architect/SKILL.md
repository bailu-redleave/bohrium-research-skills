---
name: thesis-chapter-architect
description: Sectioned thesis and long-form academic working-chapter editing, native organizer-edit-workorder.json execution, cross-chapter terminology/symbol/numbering/cross-reference consistency enforcement, minimal-diff preservation of author intent, source-anchored claim and citation traceability, and explicit author-confirmation queues. Use when revising or planning multi-chapter thesis drafts, resolving advisor feedback across chapters, or auditing long-form academic consistency offline.
---

# Thesis & Long-Form Chapter Architect (`v1.0.0`)

Execute targeted edits and cross-chapter consistency synchronization on sectioned editable working chapters (including `/input/organizer-edit-workorder.json`) — delivering real editable revised chapters, grounded minimal diffs, unified terminology/symbol/numbering registries, and verifiable claim-to-source provenance without rewriting author intent or mislabeling working chapters as a completed thesis.

## Fast 2-Step Workflow

### Step 1: Inventory Working Chapters, Workorder & Cross-Refs (`init`)

```bash
python3 /skills/weekly-skill/scripts/thesis_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/chapters-inventory.csv`. Inspect `/input/organizer-edit-workorder.json` (if present), every sectioned working chapter, headings, figure/table/equation cross-references, citations, and `/input/case.json` `output_contract`.

### Step 2: Populate Revision Spec & Build Editable Chapters (`build`)

Update `/app/work/thesis-spec.starter.json` -> `/app/work/thesis-spec.json`:
- **`edit_workorder_items[]`**: Account for 100pct of targets in `/input/organizer-edit-workorder.json` with `item_id`, `target_chapter`, `action_type` (`targeted_edit`, `consistency_sync`, `citation_fix`, `structure_plan`, `numbering_fix`, `deferred_for_author_review`), `status`, `affected_sections[]`, and `resolution_summary`.
- **`input_chapters[]`**: Account for 100pct of files in `chapters-inventory.csv` with explicit `role` and `edit_status`.
- **`consistency_registry`**: Populate `terminology_terms[]` (with `canonical_term`, `forbidden_legacy_variants[]`, `affected_chapters[]`), `symbol_table[]` (`symbol`, `definition`, `unit`, `affected_chapters[]`), and `numbering_and_crossrefs[]`.
- **`chapter_deliverables[]`**: Provide full editable revised working chapters (`output_filename`, `content_markdown` or `content_file`) emitted to `/app/output/chapters/`; engine scans every emitted chapter to block residual `forbidden_legacy_variants`.
- **`diff_records[]`**: Record minimal before/after edits (`diff_id`, `chapter_rel`, `section_locator`, `workorder_ref`, `original_excerpt`, `revised_excerpt`, `reason`, `author_intent_preserved`); every `original_excerpt` is snapped against `/input/`.
- **`claim_source_map[]`** & **`author_confirmation_items[]`**: Anchor every verified quantitative claim/citation via `snap_quote_5level` (`verified_in_input`), and queue missing citations, conflicts, or unverified facts under `author_confirmation_items[]`. Populate extra keys under **`contract_fields`**.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/thesis_engine.py build \
  --spec /app/work/thesis-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Long-Form Writing Rules

1. **Working Chapters != Completed Thesis**: Treat `/input/` as sectioned editable working chapters scoped by `organizer-edit-workorder.json`; never claim a finalized or defense-ready complete thesis.
2. **Real Editable Outputs + Minimal Diffs**: Emit full editable revised chapters under `/app/output/chapters/` and change only what is needed, preserving author voice and intent.
3. **Zero Residual Cross-Chapter Drift**: Eliminate all `forbidden_legacy_variants` across every affected chapter and keep symbols, numbering, and cross-references synchronized.
4. **Offline Source Grounding**: Never invent references, experimental values, or live online database lookups; flag gaps explicitly in `author_confirmation_items[]`.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with workorder accounting, consistency registry, diff ledger, claim-source map, author confirmations, and scorecard)
- `chapters/<file>` (real editable revised working chapters), `thesis-revision-report.md`, `chapter-diffs.csv`, `claim-source-map.csv`, `consistency-registry.json`, `operations-log.json`, `validation.json`
- Standalone `verify_thesis_revision.py` (verifies emitted chapters, zero legacy-term leaks, and input SHA-256 immutability)

In your final reply, concisely summarize workorder execution, cross-chapter terminology/symbol/numbering updates, minimal diffs preserving author intent, items queued for author confirmation, and `/app/output/` deliverables.
