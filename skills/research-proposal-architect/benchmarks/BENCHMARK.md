# Local Deterministic Ablation Benchmark — `research-proposal-architect`

| Probe | Injected Defect | Expected Gate Result |
|---|---|---|
| 1 | Research objective omitted from `alignment_matrix[]` | Blocked by `element_alignment_closure` (`rc != 0`) |
| 2 | Milestone `end_month` exceeds `horizon_months` | Blocked by `schedule_and_budget_feasibility` (`rc != 0`) |
| 3 | Itemized budget exceeds `budget_cap` or mismatches `reported_total_cost` | Blocked by `schedule_and_budget_feasibility` (`rc != 0`) |
| 4 | Vague fallback (`"be careful"`) in `risk_and_fallbacks[]` | Blocked by `risk_triggers_and_fallbacks` (`rc != 0`) |
| 5 | Fabricated quote absent from `/input/` | Blocked by `evidence_quote_grounding` (`rc != 0`) |
| 6 | Unnegated "world-leading" hype or false IRB approval claim | Blocked by `no_hype_or_prospective_overclaim` (`rc != 0`) |
