# Domain Rules: Versioned Scientific KB Q&A

1. **Exact Coordinate Provenance**: Every citation must bind `source_id`, `version_tag`, `sha256_prefix`, `paragraph_id`, `location`, and verbatim `quote` verified via `snap_quote_5level`.
2. **Honest Abstention**: When the local KB lacks evidence for a question, emit `answer_status: "insufficient_evidence"` with an explicit `missing_evidence_note` stating what is absent — never hallucinate answers from general knowledge.
3. **Version Disambiguation & Conflicts**: Always distinguish drafts/preprints/superseded versions from authoritative final/revised versions using administrative version notes and hashes; cite both versions when they disagree.
4. **No Invented External State**: Never invent external PDFs, Zotero accounts, or publisher revisions not present in `/input/`.
