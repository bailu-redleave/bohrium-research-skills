# Reviewer Guide — `cross-lingual-retriever`

## Inspection Checklist

1. **Workflow Entry**: `SKILL.md` defines a concise 2-step JSON pipeline (`init` -> `build --strict`) keeping runtime overhead well inside Harbor's 64-request / 900-second budget.
2. **Work-vs-View Deduplication**: `scripts/cross_lingual_engine.py` hashes every input file (`SHA-256`), flags byte-identical exact duplicates (`sha256_duplicate_of`), and enforces unique canonical `work_id` and DOI deduplication in `works-dedup.csv`.
3. **Provenance Preservation**: `views-ledger.csv` retains `source_rel`, `work_id`, `doi`, `version_role`, `body_language`, `original_language`, `attribution`, `is_duplicate_of`, and `sha256` for 100pct of `/input/` files.
4. **Independent Re-verification**: Every run generates `/app/output/verify_cross_lingual.py`, enabling standalone auditing of view completeness, exact-duplicate collapsing, DOI uniqueness, and input immutability.
5. **Reproducible Local Evidence**: Run `python3 -B -m unittest discover -s tests -v` and `python3 -B benchmarks/run_ablation.py` to inspect all 6 deterministic ablation probes against synthetic fixtures.
