# Local Deterministic Ablation Benchmark — `cross-lingual-retriever`

All ablation probes execute strictly on synthetic fixtures under `examples/minimal-demo/` and verify deterministic enforcement of 6 cross-lingual failure modes:

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | Byte-identical exact duplicate promoted as separate work (`work_id` split) | Blocked by `work_level_dedup_and_exact_duplicates` (`rc != 0`) |
| 2 | Same DOI double-counted across two `canonical_works[]` | Blocked by `work_level_dedup_and_exact_duplicates` (`rc != 0`) |
| 3 | `english_abstract_only` work claiming `full_text_verified: true` | Blocked by `abstract_only_and_translation_boundaries` (`rc != 0`) |
| 4 | Detected DOI or attribution omitted on a readable literature view | Blocked by `view_accounting_doi_lang_attribution` (`rc != 0`) |
| 5 | Fabricated verbatim quote absent from `/input/` | Blocked by `evidence_quote_grounding` (`rc != 0`) |
| 6 | Unnegated overclaim of live coverage / unseen languages / new external study | Blocked by `no_live_unseen_newstudy_overclaim` (`rc != 0`) |

Run locally via:
```bash
python3 -B benchmarks/run_ablation.py
```
