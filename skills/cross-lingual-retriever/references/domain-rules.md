# Cross-Lingual Retrieval Domain Rules & Epistemic Boundaries

## 1. Work-vs-View Taxonomy

| `version_role` | Meaning | Counted as New Work? | `full_body_available` |
|---|---|---|---|
| `original_body` | Primary full-text manuscript in its original publication language (e.g., Portuguese or English) | Yes (1 canonical work per unique work/DOI) | `true` |
| `publisher_full_translation` | Official full-text translation issued by the publisher/journal | No — group under original `work_id` | `true` (translated body) |
| `english_abstract_only` | English abstract/metadata record without full body text | Only if no other view of that work exists; `full_text_verified` MUST stay `false` | `false` |
| `exact_duplicate` | Byte-identical or verbatim duplicate of another local file | Never — must carry `is_duplicate_of` and share primary `work_id` | Inherits primary |
| `bilingual_edition` | Parallel bilingual publication containing both source and target bodies | Yes (1 canonical work) | `true` |

## 2. Mandatory Provenance Fields

Every readable literature view in `corpus_views[]` MUST preserve:
- `source_rel`: relative path inside `/input/`
- `work_id`: canonical work identifier shared across all views of the same paper
- `doi`: normalized DOI (`10.xxxx/...`) whenever present in source text
- `version_role`: exact role from the taxonomy above
- `body_language`: language of this file's text (`pt`, `en`, `zh`, `ja`, `de`, `bilingual`, etc.)
- `original_language`: language in which the underlying study was originally published
- `attribution`: authors, year, journal/publisher, and translator notice (when applicable) strictly from `/input/`

## 3. Terminology & Mistranslation Control

- Never rely on blind literal machine translation of a full question.
- Build a structured `terminology_glossary[]` recording source term, discipline-aligned target equivalents, translation method, semantic drift risk, and back-translation verification.
- Record every false positive, literal-translation trap, abstract-only limit, and collapsed duplicate in `mistranslation_audit[]`.

## 4. Forbidden Overclaims (Offline Finite Corpus)

Never assert (outside explicit negation):
- Live database search or online index coverage (`live coverage`, `queried live Crossref/PubMed`)
- Coverage of unseen languages absent from `/input/`
- Discovery of new external studies outside `/input/`
- Full-body methodological verification derived solely from an `english_abstract_only` view
