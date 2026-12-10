# Deterministic Patent-Intelligence Ablation Benchmark (`patent-tech-retriever`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Publication-vs-Grant Conflation Caught**: Putting `WO2022101234A1` into `grant_number` -> `patent_number_disambiguation = WARN`.
2. **Exhaustive Family Overclaim Caught**: Setting `exhaustive_family_claimed = True` -> `family_scope_boundary_honesty = WARN`.
3. **WO Merged-OCR Boundary Omitted**: Logging a `wo_ocr_merged` claim version with empty `ocr_boundary_note` -> `source_located_claims_and_wo_ocr = WARN`.
4. **Offline Official Legal Status Overclaim Caught**: Setting `current_official_legal_status = "active_confirmed"` without live official register verification -> `legal_status_epistemic_bounds = WARN`.
5. **Fabricated Quote Caught**: Supplying a quote absent from `uspto_patent_us11900001b2.md` -> `evidence_quote_grounding = WARN`.
6. **Unnegated FTO / Live Legal Status Overclaim Caught**: Claiming `"current official legal status is active with freedom-to-operate clearance"` -> `no_patent_overclaim_guard = WARN` (while negated disclaimers pass).

Run:

```bash
python3 benchmarks/run_ablation.py
```
