---
name: thesis-chapter-architect
description: "Multi-chapter working-draft editing and cross-chapter terminology/symbol/numbering/citation synchronization with native tracked-changes `.docx` & Markdown exports and offline workorder compliance."
license: MIT
metadata:
  version: "2.0.0"
  compatibility: "Python 3.9+ stdlib (optional headless LibreOffice PDF preview)"
---

# Thesis & Long-Form Chapter Architect (`v2.0.0`)

> Budget guard: **64 requests / 900 s / 16,384 tokens**. Finish in 3 clean commands (`init` -> non-blocking `build` -> native OOXML tracked-changes `.docx` export). Detailed rules in [references/domain-rules.md](./references/domain-rules.md).

## Four Hard Editing Red Lines
1. **Targeted Minimal Diffs Only**: Execute 100% of `/input/organizer-edit-workorder.json` targets with localized edits preserving author intent, equations, tables, and captions — never unsolicited whole-paragraph rewrites.
2. **Working Chapters != Completed Thesis**: Respect the offline local scope declared in `organizer-edit-workorder.json`; never claim a finalized thesis or live cloud sync.
3. **Zero Residual Terminology / Numbering / Citation Drift**: Eliminate all `forbidden_legacy_variants` across every exported chapter and synchronize cross-references & bibliography entries.
4. **Real Editable & Tracked-Changes Deliverables**: Emit revised Markdown chapters (`/app/output/chapters/`), native Word Tracked Changes (`revised-tracked.docx` using `<w:del>`/`<w:ins>`), clean accepted `revised-clean.docx`, and `chapter-diffs.csv`.

## Step 1: Inventory Working Chapters & Workorder (`init`)

```bash
S=/skills/weekly-skill/scripts
python3 "$S/thesis_engine.py" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/thesis-spec.starter.json /app/work/thesis-spec.json
```

Read `/app/work/corpus-digest.md` and `/app/work/chapters-inventory.csv`. Map every target in `/input/organizer-edit-workorder.json` (if present) and all cross-chapter terminology/symbol/numbering/citation dependencies.

## Step 2: Populate Revision Spec, Build Non-Blocking & Export Tracked DOCX (`build` + `docx_tracked_export`)

Update `/app/work/thesis-spec.json` (`edit_workorder_items[]`, `input_chapters[]`, `consistency_registry`, `chapter_deliverables[]`, `diff_records[]`, `claim_source_map[]`, `author_confirmation_items[]`, `contract_fields`). Write `/app/work/answer.md`, then run (default non-blocking `rc=0`; inspect `validation.json` and fix any flagged error):

```bash
python3 "$S/thesis_engine.py" build --spec /app/work/thesis-spec.json --answer-file /app/work/answer.md \
  --case /input/case.json --input /input --index /app/work/material-index.json \
  --work /app/work --output /app/output
python3 "$S/docx_tracked_export.py" --spec /app/work/thesis-spec.json --output /app/output --render-pdf
python3 /app/output/verify_thesis_revision.py /app/output
```

## `/app/output/` Deliverables
`result.json`, `chapters/<file>`, `revised-tracked.docx` (native `<w:del>`/`<w:ins>`), `revised-clean.docx`, `chapter-diffs.csv`, `claim-source-map.csv`, `consistency-registry.json`, `thesis-revision-report.md`, `validation.json`, `verify_thesis_revision.py`.
