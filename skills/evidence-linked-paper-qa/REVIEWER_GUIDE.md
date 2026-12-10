# Reviewer Guide — `evidence-linked-paper-qa` v1.0.0

## Architecture Overview

| Component | Purpose |
|---|---|
| `SKILL.md` | Agent 2-command execution protocol resolving both `/skills/literature-qa` and `/skills/weekly-skill` |
| `scripts/qa_engine.py` | Pure stdlib engine: numbered paragraph indexing, full-paper export + 34 KB digest, 8 deterministic QA guardrails, `verify_qa.py` generator |
| `scripts/core_guardrails.py` | Shared 5-level quote snapper, numeric token extractor, early non-overwriting checkpoint, strict `output_contract` adapter & validator |
| `references/domain-rules.md` | 4-level answer status, `reported` vs `inferred` rules, condition preservation & numeric fidelity policy |
| `assets/qa-spec-template.json` | Reusable `qa-spec.json` schema template |
| `examples/minimal-demo/` | Synthetic 4-paragraph English paper + 3 Chinese questions (full answer, cross-section synthesis with conditions, and honest `insufficient_evidence` for unreported parameter) |
| `tests/test_workflow.py` | Strict E2E test verifying dual JSON outputs, quote grounding, and live `verify_qa.py` CLI |
| `benchmarks/run_ablation.py` | 6 adversarial probes verifying every guardrail |
