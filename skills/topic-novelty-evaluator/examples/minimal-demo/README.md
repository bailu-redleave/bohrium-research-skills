# Minimal Demo — Topic Selection & Novelty Evaluation

Synthetic bounded proposal (`sample-case.json`) and 3-source corpus (`corpus_sources.csv`) illustrating:
- 5-slot falsifiable RQ decomposition
- Prior-work comparison matrix with explicit `incomparability_reason` (PubMed abstracts vs n2c2 clinical protocols; 7B single-GPU vs 70B 4x A100)
- Novelty boundary classification (`scenario_transfer` + `partially_covered` vs `SRC-01`/`SRC-02`)
- Counter-evidence accounting (`SRC-03` reporting 11.4%–18.6% error on negated multi-hop exclusion criteria for `<13B` models!)
- Conditional feasibility verdict (`high_risk_needs_redesign`) grounded in actual hardware/data constraints

Note: Synthetic example for unit tests and interface verification only, not a formal evaluation case.
