# Domain Rules: Scientific Claim Verification & Evidence Grounding

## 1. Four-Level Verdict Decision Matrix

| Verdict | Required Conditions | Common Failure Modes Prevented |
|---|---|---|
| `supported` | Complete source context entails **every** component of the claim (entity, direction/comparator, numeric value & unit, statistical significance, causal strength, scope/conditions) with no unresolved conflict. | Marking "topic-related" passages as supported; ignoring `p > 0.05` or `not significant`; accepting unverified secondary citations as proof. |
| `partially_supported` | At least one independent sub-claim is entailed, while another sub-claim is `insufficient_evidence` or narrowed in scope/magnitude/conditions; OR multiple sources conflict and require qualification. | Collapsing a half-true compound claim into `supported` or falsely rejecting the true half as `contradicted`. |
| `contradicted` | Source evidence **explicitly states an incompatible fact**: opposite comparator direction, conflicting reported measurement under matching conditions, or direct null/negative experimental evidence refuting a positive assertion. | Confusing absence of evidence / untested extrapolation with experimental disproof! |
| `insufficient_evidence` | Corpus does not address the claim, only mentions the topic generally, omits denominator/control/condition needed to evaluate, relies only on unverified secondary citation, or source is unreadable/missing. | Guessing from world knowledge or label stereotypes instead of reading actual input materials. |

## 2. Compound Claim Decomposition (`sub_claims[]`)

Split whenever a claim combines multiple verifiable propositions, tagging each with one of four canonical dimensions:
- `fact`: Presence of an entity, measurement, method, sample size, or observed event.
- `comparison`: Direction, ranking, magnitude difference, fold-change, or statistical significance (`higher/lower`, `p < 0.05`, `outperforms`).
- `causal`: Mechanistic or causal relation (`causes`, `drives`, `induces`, `mediates`, `prevents`) — verify correlation is not overstated as causation!
- `scope`: Population, species (`in vitro` vs `mice` vs `human`), dosage, duration, universal quantifiers (`all`, `always`, `only`), or generalizability.

### Parent-Child Aggregation Rules
1. Any `contradicted` sub-claim → parent **cannot** be `supported` (use `contradicted` if core assertion is refuted, or `partially_supported` if distinct non-core part is supported while another is contradicted).
2. Mix of `supported` and `insufficient_evidence` / `partially_supported` → parent MUST be `partially_supported`.
3. All sub-claims `insufficient_evidence` → parent MUST be `insufficient_evidence`.
4. All sub-claims `supported` with no external conflict → parent is `supported`.

## 3. High-Risk Academic Reading Pitfalls

1. **Unsupported Extrapolation ≠ Contradiction**: "Paper tested mice; claim says effective in human patients" → `insufficient_evidence` (or `partially_supported` if claim also states the mouse finding), NEVER `contradicted` unless the paper explicitly reports human trial failure.
2. **Abstract vs. Body / Table Discrepancy**: Always check Results text, Tables, and Discussion/Limitations; Abstracts frequently omit null subgroups, small `n`, or caveats.
3. **Secondary Citations (转引)**: If Paper A only says "Smith et al. (2019) reported X" without presenting primary data, set `"secondary_citation": true` and note whether the primary source is inside `/input/`.
4. **Dual-Source Conflicts**: Always cite BOTH `source_a` and `source_b` with exact `source_id`, `location`, `paragraph_id`, and verbatim `quote` in `conflicting_sources[]`, and issue a qualified verdict.
5. **Comparator, Negation, Significance & Unit Preservation**: Never drop `not`, `no significant difference`, `n.s.`, `trend`, `only at high dose`, or unit prefixes (`mg/L` vs `µg/L`, `%` vs `fold`).
