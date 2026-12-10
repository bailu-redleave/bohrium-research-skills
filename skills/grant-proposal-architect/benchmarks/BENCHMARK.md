# Ablation Benchmark — `grant-proposal-architect`

`benchmarks/run_ablation.py` verifies 6 deterministic grant-writing guardrails by injecting controlled failures into a clean passing baseline and asserting that `grant_engine.py build --strict` blocks every defect (nonzero exit + targeted check set to `WARN`):

| Probe | Defect Injected | Guardrail Checked | Expected Result |
|---|---|---|---|
| 1 | Empty `research_foundation_and_feasibility` element | `seven_elements_coverage` | Blocked (`WARN`, rc=1) |
| 2 | Drop `OBJ_02` from `alignment_matrix[]` (mismatched objectives vs route/KPI) | `cross_element_alignment` | Blocked (`WARN`, rc=1) |
| 3 | Mark `missing_applicant_evidence` claim illegally as `completed` | `completion_and_attribution_separation` | Blocked (`WARN`, rc=1) |
| 4 | Inject fabricated `verbatim_quote` absent from `external_source_paper.md` | `three_level_quote_grounding` | Blocked (`WARN`, rc=1) |
| 5 | Inject unnegated `"world-leading"` / `"国际领先"` buzzword in innovation prose | `no_unverifiable_hype_guard` | Blocked (`WARN`, rc=1) |
| 6 | Inject unnegated `"applicant authored the supplied external paper"` overclaim | `no_policy_or_attribution_overclaim` | Blocked (`WARN`, rc=1) |

Run:
```bash
python3 benchmarks/run_ablation.py
```
