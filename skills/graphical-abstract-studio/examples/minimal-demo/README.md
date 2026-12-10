# Minimal Demo (Illustrative Synthetic Sample)

> **Note**: Synthetic interface example only — NOT an official test case or formal output.

```bash
python3 ../../scripts/schematic_engine.py init \
  --case sample-case.json --input . --work /tmp/sc_work --output /tmp/sc_out
```

Inspect `/tmp/sc_work/case-brief.md` and `/tmp/sc_work/schematic-spec.starter.json`, fill entities/relations citing `sample-source:P001`, then run `build` to emit `.svg`, `.pdf`, `.png`, `entity-relation-provenance.csv`, `reproduce.py`, `validation.json`, and `result.json`.
