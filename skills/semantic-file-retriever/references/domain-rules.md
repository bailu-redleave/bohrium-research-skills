# Domain Rules: Scientific Semantic File Retrieval & Section Localization

1. **Section-Level Localization**: Never return just a filename. Anchor every hit to `source_id`, `version_tag`, `sha256_prefix`, `section`, `physical_page` / `printed_page`, `paragraph_id`, `first_sentence`, and verbatim `quote` verified via `snap_quote_5level`.
2. **Strict Hard-Filter Enforcement**: Treat year, project ID, file type, version, and permission filters as hard constraints. If 0 files satisfy them, return `no_match_under_constraints` with `constraint_failure_note` — never silently relax filters.
3. **6-Dimension File Governance**: Inventory file type, metadata fields, directory tier, octal permissions, duplicate groups (SHA-256), and version relationships. Never count duplicate downloads or superseded drafts as independent evidence.
4. **Honest Exception Handling**: Quarantine empty, corrupt, encrypted, or no-text-layer PDFs honestly in `exceptions[]`.
