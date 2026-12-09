# Reviewer Guide — `topic-novelty-evaluator` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol (`init` -> 4-pillar modeling -> `build`) |
| `scripts/eval_engine.py` | Pure stdlib engine: corpus/proposal indexing, 32 KB digest, 9 deterministic guardrails, CSV/JSON/Markdown exports, `verify_evaluation.py` generator |
| `scripts/core_guardrails.py` | Shared 5-level quote snapper, early non-overwriting partial checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | Canonical 4-pillar taxonomies, anti-overclaim rules, and premise status definitions |
| `assets/eval-spec-template.json` | Reusable `eval-spec.json` schema template |
| `examples/minimal-demo/` | Synthetic bounded proposal & 3-source corpus demo with a partially covered novelty claim, a counter-evidence paper, and an explicit hardware constraint |
| `tests/test_workflow.py` | Strict E2E test + live `verify_evaluation.py` CLI + corrupt PDF quarantine |
| `benchmarks/run_ablation.py` | 6 adversarial probes verifying every core guardrail |
