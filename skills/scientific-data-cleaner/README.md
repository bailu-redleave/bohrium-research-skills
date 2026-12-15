# Scientific Data Cleaner (`scientific-data-cleaner` v1.1.0)

Zero-dependency Python 3.9+ minimal-core declarative scientific data cleaning, encoding/zero-width/mojibake/unit/date/dedup/sentinel repair, cell-level audit logging (`CSV` + `JSON`), and zero-drift quality report reconciliation engine.

## Quick Start

```bash
python3 -B scripts/clean_engine.py init \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --work /tmp/clean_work \
  --output /tmp/clean_out

python3 -B scripts/clean_engine.py build \
  --spec assets/clean-spec-template.json \
  --case examples/minimal-demo/sample-case.json \
  --input examples/minimal-demo \
  --index /tmp/clean_work/material-index.json \
  --work /tmp/clean_work \
  --output /tmp/clean_out --strict

python3 -B /tmp/clean_out/reproduce_clean.py --output-dir /tmp/clean_out --input-dir examples/minimal-demo
```

## Verification

```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```

## Scope & Limitations

- Built for published aggregate table transcriptions with injected storage/encoding/unit/date/dedup faults, data dictionaries, per-metric QC rules, and explicit cleaning workorders.
- Never modifies `/input/`, never silently imputes missing/invalid values (`missing_entry`, `invalid_sentinel`, `not_detected`, `below_LOD`/`BDL`/`BQL`) with mean/median/0, never guesses ambiguous dates, and never infers raw population statistics.
- Does not perform hypothesis testing, statistical modeling, or publication plotting.
