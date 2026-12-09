# Domain Rules: Literature Classification, Naming, Deduplication & Rollback

1. **Materialize Real Files Non-Destructively**: Never stop at a text recommendation list. Materialize every file into `/app/output/library/` via SHA-256-verified copy, keeping `/input/` read-only.
2. **Preserve Versions & Archive Duplicates**: Never delete duplicates or older preprints; archive under `_archive/<reason>/` and document `primary_source_rel` ↔ `related_source_rel` in `version_relationships[]`.
3. **Zero Fabricated Metadata**: Extract only observable title/author/year/venue/DOI from actual input files. Missing fields degrade gracefully (`UnknownAuthor`, `NoYear`, listed in `missing_fields[]`) rather than inventing DOIs, publisher revisions, or external Zotero records.
4. **Controlled Tagging**: Normalize synonyms and enforce that all assigned tags belong to `tag_taxonomy.controlled_tags`.
5. **Honest Quarantine & Idempotent Rollback**: Empty/corrupt/encrypted/scan-only files go to `_quarantine/` with explicit recovery notes in `exceptions[]`. Every materialized copy is logged in `operations-log.json` and verifiable/reversible via `rollback.py`.
