---
name: zotero-library-ai-agent
description: "Zotero 10.0.7 SDK and preinitialized SQLite scientific library AI workflow engine — handling DOI/frozen-metadata/RIS/local-publisher ingestion, zero-duplicate notes/tags/attachments updates, strict read-only local policy enforcement (C03 readonly), image-only patent out-of-scope detection, and verbatim itemKey-anchored library Q&A."
---

# Zotero Library AI Agent (`v1.0.0`)

Operate cleanly on real preinitialized Zotero 10.0.7 SDK & SQLite libraries across DOI, frozen metadata, RIS, and local publisher records — enforcing zero-duplicate ingestion, verifiable notes/tags/attachments, strict read-only local policy compliance (`C03 readonly`), explicit image-only patent out-of-scope refusal, and library-grounded Q&A without claiming cloud/shared-account permissions or semantic AI success from activation alone.

## Fast 2-Step (+ Zotero 10.0.7 SDK) Workflow

### Step 1: Inventory Library SQLite, RIS/DOI Sources, Read-Only Policy & Image-Only Controls (`init`)

```bash
python3 /skills/weekly-skill/scripts/zotero_sdk_engine.py init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

Read `/app/work/zotero-digest.md`, `/app/work/material-index.json`, and `environment/resources.yaml`:
- **If `readonly_policy_detected=true` (e.g. `C03 readonly`)**: DO NOT mutate `zotero.sqlite`! Halt writes cleanly, prove `post_sha256 == pre_sha256`, record explicit organizer-local read-only refusal, and perform read-only inspection/Q&A only.
- **If any PDF has `is_image_only=true` (image-only patent scan)**: Flag it in `out_of_scope_controls[]` as out-of-scope rather than fabricating metadata or answers.
- **When writable**: Use the preinstalled Zotero 10.0.7 SDK / preinitialized `zotero.sqlite` (already snapshotted in `/app/work/snapshots/`) to import/update fields by explicit provenance priority, attach tags/notes/attachments to exact verified `itemKey`/`itemID` with 0 duplicates, and answer personal-library questions strictly from verified in-library items (`item_key` + verbatim `quote`).

### Step 2: Enforce 9 Zotero Guardrails & Emit Deliverables (`build --strict`)

Edit `/app/work/zotero-spec.starter.json` -> `/app/work/zotero-spec.json` and run:

```bash
python3 /skills/weekly-skill/scripts/zotero_sdk_engine.py build \
  --spec /app/work/zotero-spec.json --case /input/case.json \
  --index /app/work/material-index.json --work /app/work --output /app/output --strict
```

## Five Hard Zotero Library Red Lines

1. **Read-Only Local Policy Enforcement**: When read-only policy applies (`C03 readonly`), halt all writes and prove `zotero.sqlite` SHA-256 is byte-identical.
2. **Image-Only Patent Out-of-Scope Control**: Detect zero-text-layer image-only PDFs and flag them honestly as out-of-scope controls; never invent text or claims.
3. **Zero Cloud/Shared-Account or Activation-Only Hype**: Explicitly set `cloud_or_shared_account_claimed=false` and `semantic_ai_claimed_from_activation_only=false`.
4. **Zero Duplicate Entries**: Deduplicate by canonical DOI / normalized title+year before writing; record `duplicates_created=0` and exact pre/post SQLite SHA-256.
5. **Library-Grounded Q&A Only**: Bind every answer to a real `item_key` and verbatim `quote` from the local library; abstain honestly for out-of-library queries.

## `/app/output/` Deliverables

- `result.json`, `zotero-report.md`, `library-items.csv`, `operation-trace.json`, `validation.json`, `verify_zotero_agent.py`
