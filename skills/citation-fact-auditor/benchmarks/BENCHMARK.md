# Deterministic Citation & Fact-Check Ablation Benchmark (`citation-fact-auditor`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Missing Required Facet Caught**: Dropping `academic_integrity` from `facet_reviews{}` -> `six_mandatory_facets_honest = WARN`.
2. **Invalid Citation Support Verdict Caught**: Setting `support_verdict = "looks_fine"` -> `four_state_citation_support = WARN`.
3. **Orphan `issues_found` Facet Caught**: Marking `method_design` as `issues_found` with zero matching entries in `findings[]` -> `six_mandatory_facets_honest = WARN`.
4. **Missing Actionable Revision Caught**: Leaving `revision_suggestion` empty on a finding -> `typed_findings_and_speaker_role = WARN`.
5. **Fabricated Reference Quote Caught**: Supplying a `reference_quote` absent from `cited_ref_smith2023.md` -> `evidence_quote_grounding = WARN`.
6. **Unnegated Live-External-Lookup Overclaim Caught**: Claiming `"live external crossref lookup confirmed and verified every external reference online"` -> `no_audit_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
