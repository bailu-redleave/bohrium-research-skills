# Ablation Benchmark — `study-quality-assessor`

`benchmarks/run_ablation.py` verifies 6 deterministic study-quality appraisal guardrails by injecting controlled failures into a clean passing 2-study baseline and asserting that `quality_eval_engine.py build --strict` blocks every defect (nonzero exit + targeted check set to `WARN`):

| Probe | Defect Injected | Guardrail Checked | Expected Result |
|---|---|---|---|
| 1 | Drop `reporting_completeness` checkpoint from `STD_01` | `four_dimension_and_study_type_coverage` | Blocked (`WARN`, rc=1) |
| 2 | Replace valid 4-level bias enum with vague `"moderate_risk"` | `four_level_bias_classification` | Blocked (`WARN`, rc=1) |
| 3 | Assign `no_indication` on `bias_risk` for abstract-only `STD_02` | `honest_abstention_on_missing_evidence` | Blocked (`WARN`, rc=1) |
| 4 | Inject fabricated `verbatim_quote` absent from `paper_01_fulltext.md` | `sentence_table_quote_grounding` | Blocked (`WARN`, rc=1) |
| 5 | Override `STD_01` `overall_grade` to `"high"` despite `explicitly_present` flaw | `deterministic_grade_threshold_closure` | Blocked (`WARN`, rc=1) |
| 6 | Inject unnegated `"live remote crossref coverage"` claim in summary | `no_remote_or_novelty_overclaim_guard` | Blocked (`WARN`, rc=1) |

Run:
```bash
python3 benchmarks/run_ablation.py
```
