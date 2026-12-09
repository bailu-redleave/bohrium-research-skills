# Minimal Demo (Illustrative Synthetic Sample)

> **Note**: Synthetic interface example only — NOT an official evaluation case or formal test output.

```bash
python3 ../../scripts/revision_engine.py init \
  --case sample-case.json --input . --work /tmp/rev_work --output /tmp/rev_out
```

Inspect `/tmp/rev_work/case-brief.md`, `/tmp/rev_work/baseline-numbered.md`, and `/tmp/rev_work/revision-plan.starter.json`, fill exact-anchor edits and responses, then run `build` to emit `revised-manuscript.md`, `tracked-changes-manuscript.md`, `manuscript.diff`, `response-to-reviewers.md`, `revision-matrix.csv`, `missing-evidence-checklist.md`, `validation.json`, and `result.json`.
