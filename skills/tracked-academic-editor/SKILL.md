---
name: tracked-academic-editor
description: Tracked academic manuscript editing, native organizer-edit-workorder.json execution, minimal-diff revision control, cross-section terminology/symbol/numbering/citation synchronization, versioned editable document export, and author accept/reject revision ledgers. Use when executing targeted edits on sectioned editable working chapters with full before/after traceability and format preservation.
---

# Tracked Academic Editor (`v1.0.0`)

Execute targeted, traceable academic edits scoped by `/input/organizer-edit-workorder.json` on sectioned editable working chapters — emitting real editable revised chapters, minimal before/after revision diffs (accept/reject ready), synchronized terminology/symbol/numbering/citation registries, and explicit author-confirmation queues without unsolicited whole-paragraph rewrites or mislabeling working chapters as a completed thesis.

## Fast 2-Step Workflow

### Step 1: Inventory Working Chapters, Edit Workorder & Cross-References (`init`)

```bash
python3 /skills/weekly-skill/scripts/thesis_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/chapters-inventory.csv`. Inspect `/input/organizer-edit-workorder.json` (explicit edit targets and offline local workflow scope), every sectioned working chapter, headings, figure/table/equation cross-references, citations, and `/input/case.json` `output_contract`.

### Step 2: Populate Tracked Revision Spec & Export Editable Deliverables (`build`)

Update `/app/work/thesis-spec.starter.json` -> `/app/work/thesis-spec.json`:
- **`edit_workorder_items[]`**: Account for 100pct of targets in `/input/organizer-edit-workorder.json` (`item_id`, `target_chapter`, `action_type` in `{targeted_edit, consistency_sync, citation_fix, structure_plan, numbering_fix, deferred_for_author_review}`, `status`, `affected_sections[]`, `resolution_summary`).
- **`input_chapters[]`**: Account for 100pct of files in `chapters-inventory.csv` with explicit `role` and `edit_status`.
- **`consistency_registry`**: Maintain canonical `terminology_terms[]` (blocking residual `forbidden_legacy_variants[]`), `symbol_table[]`, and `numbering_and_crossrefs[]` synchronized with in-text citations and reference entries.
- **`chapter_deliverables[]`**: Emit complete editable revised working chapters (`output_filename`, `content_markdown` or `content_file`) to `/app/output/chapters/` preserving original heading hierarchy, equations, tables, captions, and author intent.
- **`diff_records[]`**: Log every localized edit (`diff_id`, `chapter_rel`, `section_locator`, `workorder_ref`, `original_excerpt`, `revised_excerpt`, `reason`, `author_intent_preserved`) so each change can be reviewed, accepted, rejected, or rolled back; every `original_excerpt` is grounded verbatim against `/input/`.
- **`claim_source_map[]`**, **`author_confirmation_items[]`** & **`contract_fields`**: Ground verified claims via `snap_quote_5level`, queue missing/ambiguous items for author decision, and populate extra keys required by `/input/case.json`.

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

Resolve any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Tracked Editing Rules

1. **Targeted Minimal Diffs, Never Unsolicited Full Rewrites**: Land each edit on the exact workorder target while preserving original author voice, equations, tables, and formatting.
2. **Working Chapters != Completed Thesis**: Respect the offline local scope declared in `organizer-edit-workorder.json`; never claim a finalized completed thesis or live cloud sync.
3. **Zero Residual Terminology/Citation Drift**: Eliminate all `forbidden_legacy_variants` across every exported chapter and synchronize cross-references and citations.
4. **Reversible Audit Trail**: Emit full editable `/app/output/chapters/`, `chapter-diffs.csv`, `consistency-registry.json`, `claim-source-map.csv`, and standalone `verify_thesis_revision.py`.

## Deliverables Under `/app/output/`

- `result.json`, `chapters/<file>` (editable revised working chapters), `thesis-revision-report.md`, `chapter-diffs.csv`, `claim-source-map.csv`, `consistency-registry.json`, `operations-log.json`, `validation.json`
- Standalone `verify_thesis_revision.py` (verifies emitted chapters, zero legacy-term leaks, and input SHA-256 immutability)

In your final reply, concisely summarize workorder execution, localized accept/reject diff records, synchronized terminology/numbering/citations, items queued for author confirmation, and `/app/output/` deliverables.
