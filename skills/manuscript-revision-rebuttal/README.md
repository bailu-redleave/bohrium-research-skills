# manuscript-revision-rebuttal (v1.0.0)

Offline, deterministic **Manuscript Revision & Point-by-Point Reviewer Rebuttal** engine (`challenge-2815a418`).

## Features
- Exact baseline fingerprinting (SHA-256 + 1-based line-numbered view + section/paragraph map) and frozen numeric/unit/statistic/DOI facts ledger.
- Automated reviewer comment parsing with type, severity, actionability triage, and compound multi-part sub-requirement detection.
- Exact-anchor deterministic patching (`replace_exact`, `insert_after`, `insert_before`, `delete_exact`) producing `revised-manuscript.md`, inline `tracked-changes-manuscript.md`, `manuscript.diff`, and `response-to-reviewers.md` with **recomputed post-edit line numbers & Before/After quotes**.
- 8 bidirectional consistency audits: comment coverage (with `parent_id` splitting), zero phantom edits, zero orphan edits, anti-skip-all guard, controlled-exercise overclaim guard, preserved-facts numeric/unit/DOI guard, diplomatic tone check, and strict `output_contract` check.

## Quick Start
```bash
python3 scripts/revision_engine.py init --case /input/case.json --input /input --work /app/work --output /app/output
python3 scripts/revision_engine.py build --plan /app/work/revision-plan.json --case /input/case.json --input /input --index /app/work/material-index.json --work /app/work --output /app/output
```

## Verification
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## License
MIT (see [LICENSE.txt](./LICENSE.txt)).
