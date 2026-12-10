# Thesis & Long-Form Working Chapter Domain Rules

## 1. Native `organizer-edit-workorder.json` Scope

- When `/input/organizer-edit-workorder.json` is present, every target item (`id` / `item_id` / `target_id`) MUST be explicitly tracked in `edit_workorder_items[]` with an honest `status` (`completed`, `partially_completed`, `deferred_missing_evidence`, `flagged_for_author`).
- Treat `/input/` as sectioned editable working chapters, never as a finalized or defended complete dissertation.

## 2. Four Quality Pillars

1. **Structure (`立得住`)**: Align edits to the thesis outline, research questions, and chapter argumentative roles without padding generic filler.
2. **Cross-Chapter Consistency (`连得上`)**: Synchronize canonical terms (`terminology_terms[]`), mathematical symbols and units (`symbol_table[]`), and section/figure/table/equation numbering (`numbering_and_crossrefs[]`) across every affected chapter; zero `forbidden_legacy_variants` may survive in `/app/output/chapters/`.
3. **Minimal-Diff Editability (`改得动`)**: Modify only required passages, retain author voice and core claims, emit full editable chapter files under `/app/output/chapters/`, and log every edit in `chapter-diffs.csv`.
4. **Verifiable Traceability (`查得清`)**: Anchor every quantitative result and citation in `claim-source-map.csv` using `snap_quote_5level`; queue unverified citations, missing data, or cross-chapter contradictions in `author_confirmation_items[]`.

## 3. Forbidden Overclaims

Never assert (outside explicit negation):
- That working chapters constitute a finalized, completed, or defense-ready dissertation
- That external citations or data were fetched live from online databases
- That revised chapters need no author confirmation or review
