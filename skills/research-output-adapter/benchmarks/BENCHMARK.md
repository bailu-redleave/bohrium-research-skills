# Local Deterministic Ablation Benchmark — `research-output-adapter`

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | `must_keep` caveat dropped from `adapted-output.md` | Blocked by `must_keep_evidence_retention` (`rc != 0`) |
| 2 | Retained acronym (`PPG`) left unexplained | Blocked by `acronym_expansion_and_terminology` (`rc != 0`) |
| 3 | Adapted text exceeds `max_words` budget | Blocked by `audience_genre_and_length_bounds` (`rc != 0`) |
| 4 | Numeric drift (`88.4%` -> `95.0%`) in adapted claim | Blocked by `fact_and_numeric_grounding` (`rc != 0`) |
| 5 | Fabricated source quote in `fact_anchors[]` | Blocked by `fact_and_numeric_grounding` (`rc != 0`) |
| 6 | Unnegated miracle-cure / clinical-deployment hype | Blocked by `no_hype_or_causal_overclaim` (`rc != 0`) |
