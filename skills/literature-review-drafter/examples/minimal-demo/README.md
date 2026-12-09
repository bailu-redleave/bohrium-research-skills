# Minimal Demo — Evidence-Anchored Literature Review

Synthetic 4-source corpus (`literature_corpus.csv`) illustrating:
- 100% screening coverage (`LIT-01` & `LIT-02` fulltext included, `LIT-03` abstract-only included with strength capped at `limited_abstract_only`, `LIT-04` off-topic excluded)
- Corpus-derived themes (`Chunk Granularity Trade-Offs in Clinical RAG` and `Hybrid Sparse-Dense Reranking`) rather than generic boilerplate headings
- Direct conflict juxtaposition (`LIT-01` fine chunking gains vs `LIT-02` severed contraindication loss)
- Reverse-traceable `[EV-xx]` citations verified by `verify_review.py`

Note: Synthetic example for unit tests only; not a formal platform case.
