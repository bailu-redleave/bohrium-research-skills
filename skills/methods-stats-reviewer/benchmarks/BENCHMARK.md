# Deterministic Manuscript-Quality-Review Ablation Benchmark (`manuscript-quality-reviewer`)

## Six Controlled Ablation Probes (`benchmarks/run_ablation.py`)

1. **Missing Review Facet Caught**: Dropping `academic_integrity` from `facet_reviews{}` -> `six_mandatory_facets_honest = WARN`.
2. **Missing Structural Alignment Caught**: Emptying `structural_alignment.abstract_vs_body` -> `structural_alignment_checked = WARN`.
3. **Invalid Issue Class Caught**: Using unrecognized `issue_class = "style_nitpick"` -> `typed_findings_and_speaker_role = WARN`.
4. **Orphan `issues_found` Facet Caught**: Marking `citation_support` as `issues_found` with zero matching findings -> `six_mandatory_facets_honest = WARN`.
5. **Fabricated Dual-Anchor `counter_quote` Caught**: Supplying a `counter_quote` absent from `manuscript_full_demo.md` -> `evidence_quote_grounding = WARN`.
6. **Unnegated External-Check / Guaranteed-Acceptance Overclaim Caught**: Claiming `"live external plagiarism check confirmed and guaranteed journal acceptance"` -> `no_review_overclaim_guard = WARN`.

Run:

```bash
python3 benchmarks/run_ablation.py
```
