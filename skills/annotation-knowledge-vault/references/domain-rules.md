# Domain Rules: Reading Annotation Extraction, Structured Notes & Retrieval

1. **Preserve Annotation Fidelity**: Never flatten highlights, underlines, margin notes, handwritten OCR, and web clips into a single unlabeled dump; keep `annot_type`, `color_or_tag`, `version_tag`, `page`/`location`, and verbatim `quote`.
2. **Structured Notes Back-Linked to Quotes**: Every note must specify a canonical `category` (`research_question | method | finding | reusable_insight | open_doubt | limitation`), `linked_annotation_ids[]`, and grounded verbatim evidence.
3. **Justified Links Only**: Every edge in `knowledge_links[]` requires a concrete `justification`; prevent naive keyword-only over-linking.
4. **Cross-Version Consolidation & Honest Exceptions**: Consolidate duplicate/multi-version annotations via `version_relationships[]`; never fabricate annotations for corrupt, encrypted, or no-text-layer scanned files.
