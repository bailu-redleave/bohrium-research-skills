# Reviewer Guide — `literature-screening-ranker` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent execution protocol (`init` -> domain screening/modeling -> `build`) |
| `scripts/rank_engine.py` | Pure stdlib engine: 100% candidate ingestion, duplicate/preprint/conflict detection, 10 deterministic guardrails, `verify_ranking.py` generator |
| `scripts/core_guardrails.py` | Shared 5-level quote snapper, early non-overwriting checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | 3-axis taxonomy, weighted scoring & tie-break specification, duplicate & conflict adjudication policies |
| `assets/rank-spec-template.json` | Reusable schema template for `rank-spec.json` |
| `examples/minimal-demo/` | Synthetic 6-record demo featuring a direct core paper, a preprint duplicate, a conflicting-opinion fixture, a missing-abstract record, a tied pair, and off-topic noise |
| `tests/test_workflow.py` | Strict E2E tests including live `verify_ranking.py` execution and corrupt-file quarantine |
| `benchmarks/run_ablation.py` | 6 deterministic adversarial probes verifying every guardrail catches real failure modes |

## Independent Verification Checklist

1. Run `python3 -m unittest discover -s tests -v` — verifies strict `init -> build -> verify_ranking.py` pass with zero bytecode left behind.
2. Run `python3 benchmarks/run_ablation.py` — confirms 6/6 adversarial probes (dropped record, incoherent 3-axis labels, drifted score, unresolved duplicate, missing conflict adjudication, unnegated live-DB overclaim) are caught.
3. Inspect `/app/output/verify_ranking.py` emitted at runtime — independently reproduces weighted scores, tie-breaking, and Top-K duplicate exclusion.
