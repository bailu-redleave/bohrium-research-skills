# Local Deterministic Ablation Benchmark — `paper-from-materials-architect`

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | Input material file omitted from `material_index[]` | Blocked by `material_provenance_accounting` (`rc != 0`) |
| 2 | Required manuscript section (`methods`) left empty | Blocked by `manuscript_sections_complete` (`rc != 0`) |
| 3 | Numeric drift (`86.2` silently changed to `90.0`) | Blocked by `tri_directional_numeric_alignment` (`rc != 0`) |
| 4 | Fabricated citation quote absent from `/input/` | Blocked by `citation_claim_binding` (`rc != 0`) |
| 5 | Fabricated evidence quote absent from `/input/` | Blocked by `evidence_quote_grounding` (`rc != 0`) |
| 6 | Unnegated causal overclaim / fabricated experiments | Blocked by `no_causal_or_external_overclaim` (`rc != 0`) |
