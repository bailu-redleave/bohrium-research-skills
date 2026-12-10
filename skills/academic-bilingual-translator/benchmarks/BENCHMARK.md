# Local Deterministic Ablation Benchmark — `academic-bilingual-translator`

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | Forbidden terminology variant (`细胞烈解`) leaked into translation | Blocked by `terminology_locking` (`rc != 0`) |
| 2 | Significant-digit rounding (`10.50` -> `10.5`) | Blocked by `numeric_sigfig_fidelity` (`rc != 0`) |
| 3 | Compound-unit denominator mutation (`mg/kg` -> `mg/L`) or dropped `< 0.05` | Blocked by `operator_scitoken_compound_unit_fidelity` (`rc != 0`) |
| 4 | Scientific index token drift (`PM2.5` -> `PM10`) | Blocked by `operator_scitoken_compound_unit_fidelity` (`rc != 0`) |
| 5 | Cross-reference drift (`Fig. 2a` -> `图 2b`) | Blocked by `crossref_and_citation_fidelity` (`rc != 0`) |
| 6 | Hedged source (`preliminary ... may suggest`) escalated to `确凿证明` | Blocked by `hedge_and_claim_strength_fidelity` (`rc != 0`) |
