# Domain Rules — Citation Snowballing & Identity Resolution

## 1. Directed Relation Types

- `backward_reference`: Seed (or discovered paper) cites an earlier foundational method, dataset, or baseline paper.
- `forward_citation`: Later work cites the seed (or discovered paper) to extend, benchmark, apply, or critique it.
- `co_citation`: Two papers are frequently cited together by later studies.
- `bibliographic_coupling`: Two parallel papers share key methodological references without directly citing each other.
- `method_or_dataset_link`: Shared benchmark dataset, code framework, or experimental assay connecting parallel studies.

## 2. Identity Resolution & Homonym Safety

- Merge preprint, conference, journal, and supplement forms of the same work into one `canonical_paper_id` with explicit `merge_evidence` (matching authors, title, abstract, or Crossref relation).
- Never merge papers solely by title when authors/year/DOI conflict (`same_title_different_paper`); retain distinct IDs and explain the disambiguation.

## 3. Finite Retained-Graph Honesty

- Disclose missing citation coverage (e.g., recent preprints without forward citations) in `stopping_decision.missing_citation_coverage_notes[]`.
- Never claim live remote citation API coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.
