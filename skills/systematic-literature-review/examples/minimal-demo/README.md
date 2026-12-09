# Minimal Demo (Illustrative Synthetic Sample)

> **Note**: This is a synthetic interface demonstration, NOT an official evaluation case or formal test output.

```bash
python3 ../../scripts/review_engine.py init \
  --case sample-case.json --input . --work /tmp/sr_work --output /tmp/sr_out
```

Expected outputs in `/tmp/sr_work`: `case-brief.md`, `material-index.json`, `contract-summary.json`, `review-spec.starter.json` (with `REC-02` auto-flagged as duplicate of `REC-01` via exact DOI). Early partial checkpoint written to `/tmp/sr_out/result.json`.
